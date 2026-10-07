import json
from datetime import date
from uuid import uuid4

from app.db.sqlite import get_sqlite_connection
from app.models.enhanced_analysis import AUTHORITY_TAGS, RESOURCE_TAGS, SubjectType
from app.services.log_service import write_operation_log


PERSON_RELATION_TYPES = {
    "配偶", "夫妻", "父母", "子女", "亲属", "兄弟姐妹", "实际控制", "实际使用",
    "代持", "代收", "代付", "中间人", "特定关系人", "共同控制账户",
}
COMPANY_CONTROL_RELATION_TYPES = {
    "实际控制", "实际控制人", "控制", "法定代表人", "股东", "隐名股东", "代持",
    "实际经营", "实际经营人", "受益所有人",
}


class SubjectProfileService:
    def save_profile(self, project_id: str, person_id: str, payload: dict) -> dict:
        subject_type = str(payload.get("subject_type") or "").strip()
        try:
            SubjectType(subject_type)
        except ValueError as exc:
            raise ValueError("主体类型无效") from exc
        authorities = self._list(payload.get("authorities"))
        resources = self._list(payload.get("resources"))
        duty_events = self._list(payload.get("duty_events"))
        historical_authorities, historical_resources = self._historical_period_tags(project_id, person_id)
        historical_event_types = self._historical_event_types(project_id, person_id)
        self._validate_date_range(payload.get("role_start_date"), payload.get("role_end_date"), "任职时间")
        authorities = self._validate_period_items(
            authorities, "authority_tag", AUTHORITY_TAGS | historical_authorities, "职权", payload,
        )
        resources = self._validate_period_items(
            resources, "resource_tag", RESOURCE_TAGS | historical_resources, "管理资源", payload,
        )
        duty_events = self._validate_duty_events(
            duty_events, AUTHORITY_TAGS | historical_event_types,
        )
        for field in ("related_person_ids", "controlled_account_ids", "controlled_company_ids"):
            payload[field] = self._identifier_list(payload.get(field))
        with get_sqlite_connection() as conn:
            person = conn.execute(
                "SELECT id FROM project_people WHERE project_id = ? AND id = ?",
                (project_id, person_id),
            ).fetchone()
            if not person:
                raise ValueError("主要对象不存在")
            self._validate_duty_event_entities(
                conn, project_id=project_id, person_id=person_id, events=duty_events,
            )
            self._validate_profile_scope_entities(
                conn, project_id=project_id, person_id=person_id, payload=payload,
            )
            organization_id = str(payload.get("organization_id") or "").strip() or None
            organization_type = payload.get("organization_type")
            if organization_id:
                organization = conn.execute(
                    "SELECT id, organization_type FROM project_companies WHERE project_id = ? AND id = ?",
                    (project_id, organization_id),
                ).fetchone()
                if not organization:
                    raise ValueError("任职单位不属于当前项目或已经不存在")
                organization_type = organization["organization_type"] or organization_type
            version = conn.execute(
                "SELECT COALESCE(MAX(profile_version), 0) + 1 FROM subject_enhanced_profiles WHERE project_id = ? AND person_id = ?",
                (project_id, person_id),
            ).fetchone()[0]
            profile_id = str(uuid4())
            conn.execute(
                "UPDATE subject_enhanced_profiles SET is_active = 0 WHERE project_id = ? AND person_id = ?",
                (project_id, person_id),
            )
            conn.execute(
                """
                INSERT INTO subject_enhanced_profiles (
                    id, project_id, person_id, profile_version, subject_type,
                    legal_status_tags_json, legal_status_confidence, legal_status_verification,
                    organization_id, organization_type, organization_ownership_type,
                    position_name, position_level, appointment_source,
                    role_start_date, role_end_date, public_duty_status, public_duty_confidence,
                    related_person_ids_json, controlled_account_ids_json, controlled_company_ids_json,
                    information_source_ids_json, verification_status, information_nature,
                    verified_by, verified_at, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    profile_id, project_id, person_id, version, subject_type,
                    self._json(payload.get("legal_status_tags", [])), payload.get("legal_status_confidence"),
                    payload.get("legal_status_verification", "pending"), organization_id,
                    organization_type, payload.get("organization_ownership_type"),
                    payload.get("position_name"), payload.get("position_level"), payload.get("appointment_source"),
                    payload.get("role_start_date"), payload.get("role_end_date"), payload.get("public_duty_status"),
                    payload.get("public_duty_confidence"), self._json(payload.get("related_person_ids", [])),
                    self._json(payload.get("controlled_account_ids", [])), self._json(payload.get("controlled_company_ids", [])),
                    self._json(payload.get("information_source_ids", [])), payload.get("verification_status", "pending"),
                    payload.get("information_nature", "case_assessment"), payload.get("verified_by"),
                    payload.get("verified_at"), payload.get("created_by"),
                ),
            )
            for item in authorities:
                tag = str(item.get("authority_tag") or "").strip()
                if not tag:
                    continue
                conn.execute(
                    """
                    INSERT INTO subject_authority_periods (
                        id, profile_id, project_id, person_id, authority_tag, valid_from, valid_to,
                        confidence, verification_status, information_nature, source_id, source_text, created_by
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (str(uuid4()), profile_id, project_id, person_id, tag, item.get("valid_from"), item.get("valid_to"),
                     item.get("confidence"), item.get("verification_status", "pending"),
                     item.get("information_nature", "case_assessment"), item.get("source_id"),
                     item.get("source_text"), item.get("created_by") or payload.get("created_by")),
                )
            for item in resources:
                tag = str(item.get("resource_tag") or "").strip()
                if not tag:
                    continue
                conn.execute(
                    """
                    INSERT INTO subject_resource_control_periods (
                        id, profile_id, project_id, person_id, resource_tag, valid_from, valid_to,
                        confidence, verification_status, information_nature, source_id, source_text, created_by
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (str(uuid4()), profile_id, project_id, person_id, tag, item.get("valid_from"), item.get("valid_to"),
                     item.get("confidence"), item.get("verification_status", "pending"),
                     item.get("information_nature", "case_assessment"), item.get("source_id"),
                     item.get("source_text"), item.get("created_by") or payload.get("created_by")),
                )
            for item in duty_events:
                event_type = str(item.get("event_type") or "").strip()
                event_name = str(item.get("event_name") or "").strip()
                if not event_type or not event_name:
                    continue
                conn.execute(
                    """
                    INSERT INTO case_duty_events (
                        id, project_id, main_subject_id, profile_id, event_type, event_name,
                        event_date, event_end_date, organization_id, project_name,
                        counterparty_ids_json, related_transaction_ids_json, contract_id,
                        acceptance_reference, source_document_ids_json, normal_explanations_json,
                        verification_status, confidence, information_nature, source_text, created_by
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (str(uuid4()), project_id, person_id, profile_id, event_type, event_name,
                     item.get("event_date"), item.get("event_end_date"), item.get("organization_id"), item.get("project_name"),
                     self._json(item.get("counterparty_ids", [])), self._json(item.get("related_transaction_ids", [])),
                     item.get("contract_id"), item.get("acceptance_reference"), self._json(item.get("source_document_ids", [])),
                     self._json(item.get("normal_explanations", [])), item.get("verification_status", "pending"),
                     item.get("confidence"), item.get("information_nature", "case_assessment"), item.get("source_text"),
                     payload.get("created_by")),
                )
        write_operation_log(
            project_id=project_id,
            user_id=payload.get("created_by"),
            action_type="SUBJECT_PROFILE_CONFIRMED",
            target_type="subject_enhanced_profile",
            target_id=profile_id,
            detail={
                "person_id": person_id,
                "profile_version": version,
                "subject_type": subject_type,
                "authority_tags": [item.get("authority_tag") for item in authorities],
                "resource_tags": [item.get("resource_tag") for item in resources],
                "duty_event_count": len(duty_events),
            },
        )
        if authorities:
            write_operation_log(
                project_id=project_id, user_id=payload.get("created_by"),
                action_type="SUBJECT_AUTHORITY_CHANGED", target_type="subject_enhanced_profile",
                target_id=profile_id, detail={"person_id": person_id, "authority_count": len(authorities)},
            )
        from app.services.analysis_refresh_service import analysis_refresh_service
        analysis_refresh_service.mark_changed(project_id, f"主体身份与职权画像更新：{person_id}")
        return self.get_profile(project_id, person_id, profile_id)

    def get_profile(self, project_id: str, person_id: str, profile_id: str | None = None) -> dict | None:
        with get_sqlite_connection() as conn:
            if profile_id:
                row = conn.execute(
                    "SELECT * FROM subject_enhanced_profiles WHERE project_id = ? AND person_id = ? AND id = ?",
                    (project_id, person_id, profile_id),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT * FROM subject_enhanced_profiles
                    WHERE project_id = ? AND person_id = ? AND is_active = 1
                    ORDER BY profile_version DESC LIMIT 1
                    """,
                    (project_id, person_id),
                ).fetchone()
            if not row:
                return None
            profile = self._deserialize_profile(dict(row))
            authorities = [dict(item) for item in conn.execute(
                "SELECT * FROM subject_authority_periods WHERE profile_id = ? ORDER BY authority_tag, valid_from",
                (profile["id"],),
            ).fetchall()]
            resources = [dict(item) for item in conn.execute(
                "SELECT * FROM subject_resource_control_periods WHERE profile_id = ? ORDER BY resource_tag, valid_from",
                (profile["id"],),
            ).fetchall()]
            events = [self._deserialize_event(dict(item)) for item in conn.execute(
                "SELECT * FROM case_duty_events WHERE profile_id = ? ORDER BY event_date, id",
                (profile["id"],),
            ).fetchall()]
        profile["authorities"] = authorities
        profile["resources"] = resources
        profile["duty_events"] = events
        return profile

    def resolve(self, project_id: str, person_id: str) -> dict | None:
        profile = self.get_profile(project_id, person_id)
        if not profile:
            return None
        with get_sqlite_connection() as conn:
            project = conn.execute(
                "SELECT investigation_start_date, investigation_end_date FROM projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            start = project["investigation_start_date"] if project else None
            end = project["investigation_end_date"] if project else None
            relation_rows = conn.execute(
                """
                SELECT id, subject_type, subject_id, target_type, target_id,
                       subject_text, target_text, relation_type, confidence, verification_status,
                       source_text, valid_from, valid_to
                FROM entity_relations
                WHERE project_id = ? AND verification_status != 'excluded'
                  AND ((subject_type = 'person' AND subject_id = ?) OR (target_type = 'person' AND target_id = ?))
                """,
                (project_id, person_id, person_id),
            ).fetchall()
            explicit_related_ids = set(profile["related_person_ids"])
            explicit_company_ids = set(profile["controlled_company_ids"])
            known_people = {
                row["id"] for row in conn.execute(
                    "SELECT id FROM project_people WHERE project_id = ?",
                    (project_id,),
                ).fetchall()
            }
            known_companies = {
                row["id"] for row in conn.execute(
                    "SELECT id FROM project_companies WHERE project_id = ?",
                    (project_id,),
                ).fetchall()
            }
            related_ids = explicit_related_ids & known_people
            company_ids = explicit_company_ids & known_companies
            relationships = []
            for row in relation_rows:
                if not self._overlaps(row["valid_from"], row["valid_to"], start, end):
                    continue
                is_subject = row["subject_id"] == person_id
                related_id = row["target_id"] if is_subject else row["subject_id"]
                related_type = row["target_type"] if is_subject else row["subject_type"]
                if not related_type and related_id in known_people:
                    related_type = "person"
                elif not related_type and related_id in known_companies:
                    related_type = "company"
                relation_type = str(row["relation_type"] or "")
                if related_type == "person" and relation_type in PERSON_RELATION_TYPES:
                    if related_id in known_people:
                        related_ids.add(related_id)
                    relationships.append(dict(row) | {
                        "related_entity_id": related_id,
                        "related_entity_type": "person",
                        "related_person_id": related_id,
                        "time_status": "applicable" if row["valid_from"] or row["valid_to"] else "unknown",
                    })
                elif related_type == "company" and relation_type in COMPANY_CONTROL_RELATION_TYPES:
                    if related_id in known_companies:
                        company_ids.add(related_id)
                    relationships.append(dict(row) | {
                        "related_entity_id": related_id,
                        "related_entity_type": "company",
                        "related_person_id": None,
                        "time_status": "applicable" if row["valid_from"] or row["valid_to"] else "unknown",
                    })
            related_ids.discard(person_id)
            person_ids = [person_id, *sorted(related_ids)]
            placeholders = ",".join("?" for _ in person_ids)
            explicit_account_ids = profile["controlled_account_ids"]
            account_condition = f"(owner_entity_type = 'person' AND owner_entity_id IN ({placeholders}))"
            params: list = [project_id, *person_ids]
            if company_ids:
                account_condition += f" OR (owner_entity_type = 'company' AND owner_entity_id IN ({','.join('?' for _ in company_ids)}))"
                params.extend(sorted(company_ids))
            if explicit_account_ids:
                account_condition += f" OR id IN ({','.join('?' for _ in explicit_account_ids)})"
                params.extend(explicit_account_ids)
            accounts = [dict(item) for item in conn.execute(
                f"""
                SELECT id, account_name, account_number, card_number, bank_name,
                       owner_entity_type, owner_entity_id, verification_status
                FROM project_accounts
                WHERE project_id = ? AND verification_status != 'excluded' AND ({account_condition})
                """,
                params,
            ).fetchall()]
            evidence_by_account: dict[str, list[dict]] = {item["id"]: [] for item in accounts}
            evidence_seen_for_account: set[str] = set()
            if accounts:
                evidence_rows = conn.execute(
                    f"""SELECT * FROM account_ownership_evidence
                        WHERE project_id = ? AND account_id IN ({','.join('?' for _ in accounts)})
                          AND verification_status NOT IN ('excluded', 'rejected', 'unresolved')
                        ORDER BY created_at DESC""",
                    (project_id, *(item["id"] for item in accounts)),
                ).fetchall()
                account_index = {item["id"]: item for item in accounts}
                for evidence_row in evidence_rows:
                    evidence = dict(evidence_row)
                    account = account_index.get(evidence["account_id"])
                    if not account or (
                        evidence["owner_entity_type"] != account.get("owner_entity_type")
                        or evidence["owner_entity_id"] != account.get("owner_entity_id")
                    ):
                        continue
                    evidence_seen_for_account.add(evidence["account_id"])
                    if not self._overlaps(evidence.get("valid_from"), evidence.get("valid_to"), start, end):
                        continue
                    try:
                        detail = json.loads(evidence.get("evidence_json") or "{}")
                    except (TypeError, json.JSONDecodeError):
                        detail = {}
                    evidence["source_text"] = detail.get("source_text") or detail.get("basis")
                    evidence["time_status"] = "applicable" if evidence.get("valid_from") or evidence.get("valid_to") else "unknown"
                    evidence_by_account[evidence["account_id"]].append(evidence)
            for account in accounts:
                account["ownership_evidence"] = evidence_by_account.get(account["id"], [])
                account["ownership_time_status"] = (
                    "applicable" if account["ownership_evidence"]
                    else "expired" if account["id"] in evidence_seen_for_account
                    else "unknown"
                )
            companies = []
            if company_ids:
                companies = [dict(item) for item in conn.execute(
                    f"SELECT * FROM project_companies WHERE project_id = ? AND id IN ({','.join('?' for _ in company_ids)})",
                    (project_id, *sorted(company_ids)),
                ).fetchall()]
            employment_organization = None
            employment_organization_accounts = []
            if profile.get("organization_id"):
                organization_row = conn.execute(
                    "SELECT * FROM project_companies WHERE project_id = ? AND id = ?",
                    (project_id, profile["organization_id"]),
                ).fetchone()
                if organization_row:
                    employment_organization = dict(organization_row)
                    employment_organization_accounts = [dict(item) for item in conn.execute(
                        """SELECT id, account_name, account_number, card_number, bank_name,
                                  owner_entity_type, owner_entity_id, verification_status
                           FROM project_accounts
                           WHERE project_id = ? AND owner_entity_type = 'company'
                             AND owner_entity_id = ? AND verification_status != 'excluded'
                           ORDER BY verification_status, bank_name, account_number""",
                        (project_id, profile["organization_id"]),
                    ).fetchall()]
        profile["role_applicable"] = self._overlaps(profile.get("role_start_date"), profile.get("role_end_date"), start, end)
        profile["authorities"] = [item for item in profile["authorities"] if self._overlaps(item.get("valid_from"), item.get("valid_to"), start, end)]
        profile["resources"] = [item for item in profile["resources"] if self._overlaps(item.get("valid_from"), item.get("valid_to"), start, end)]
        profile["related_person_ids"] = sorted(related_ids)
        profile["resolved_controlled_company_ids"] = sorted(company_ids)
        profile["relationships"] = relationships
        profile["controlled_accounts"] = accounts
        profile["controlled_companies"] = companies
        profile["employment_organization"] = employment_organization
        profile["employment_organization_accounts"] = employment_organization_accounts
        profile["employment_organization_account_count"] = len(employment_organization_accounts)
        profile["verified_employment_organization_account_count"] = sum(
            1 for item in employment_organization_accounts
            if item.get("verification_status") == "verified"
        )
        profile["analysis_period"] = {"start": start, "end": end}
        missing = []
        if not profile["role_applicable"]:
            missing.append("主体任职时间与项目调查期间不重合")
        if not profile.get("position_name"):
            missing.append("缺少职务")
        if profile.get("subject_type") == "NON_STATE_ENTERPRISE_MANAGER":
            if not employment_organization:
                missing.append("缺少任职单位")
            elif employment_organization.get("verification_status") != "verified":
                missing.append("任职单位尚未核实")
            elif not profile["verified_employment_organization_account_count"]:
                missing.append("任职单位尚未关联已核实对公账户")
        if not profile["authorities"]:
            missing.append("缺少调查期间有效职权")
        profile["complete"] = not missing
        profile["missing_fields"] = missing
        return profile

    @staticmethod
    def _overlaps(valid_from: str | None, valid_to: str | None, range_start: str | None, range_end: str | None) -> bool:
        if range_start and valid_to and valid_to < range_start:
            return False
        if range_end and valid_from and valid_from > range_end:
            return False
        return True

    @classmethod
    def _validate_period_items(
        cls,
        items: list[dict],
        tag_key: str,
        allowed_tags: frozenset[str],
        label: str,
        profile: dict,
    ) -> list[dict]:
        normalized = []
        seen = set()
        for item in items:
            tag = str(item.get(tag_key) or "").strip()
            if not tag:
                raise ValueError(f"{label}标签不能为空")
            if tag not in allowed_tags:
                raise ValueError(f"未知的{label}标签：{tag}")
            if tag in seen:
                raise ValueError(f"{label}标签重复：{tag}")
            seen.add(tag)
            row = dict(item)
            row[tag_key] = tag
            row["valid_from"] = row.get("valid_from") or profile.get("role_start_date")
            row["valid_to"] = row.get("valid_to") or profile.get("role_end_date")
            if not row["valid_from"] and not row["valid_to"]:
                raise ValueError(f"{label}“{tag}”至少需要填写一个生效日期")
            cls._validate_date_range(row["valid_from"], row["valid_to"], f"{label}“{tag}”有效期")
            confidence = row.get("confidence")
            if confidence is not None and not 0 <= float(confidence) <= 1:
                raise ValueError(f"{label}“{tag}”可信度必须在0到1之间")
            normalized.append(row)
        return normalized

    @staticmethod
    def _validate_date_range(start: str | None, end: str | None, label: str) -> None:
        try:
            start_date = date.fromisoformat(start) if start else None
            end_date = date.fromisoformat(end) if end else None
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{label}格式无效，请使用YYYY-MM-DD") from exc
        if start_date and end_date and start_date > end_date:
            raise ValueError(f"{label}的开始日期不能晚于结束日期")

    @staticmethod
    def _historical_period_tags(project_id: str, person_id: str) -> tuple[frozenset[str], frozenset[str]]:
        with get_sqlite_connection() as conn:
            authority_rows = conn.execute(
                "SELECT DISTINCT authority_tag FROM subject_authority_periods WHERE project_id = ? AND person_id = ?",
                (project_id, person_id),
            ).fetchall()
            resource_rows = conn.execute(
                "SELECT DISTINCT resource_tag FROM subject_resource_control_periods WHERE project_id = ? AND person_id = ?",
                (project_id, person_id),
            ).fetchall()
        return (
            frozenset(str(row[0]) for row in authority_rows if row[0]),
            frozenset(str(row[0]) for row in resource_rows if row[0]),
        )

    @staticmethod
    def _historical_event_types(project_id: str, person_id: str) -> frozenset[str]:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                "SELECT DISTINCT event_type FROM case_duty_events WHERE project_id = ? AND main_subject_id = ?",
                (project_id, person_id),
            ).fetchall()
        return frozenset(str(row[0]) for row in rows if row[0])

    @classmethod
    def _validate_duty_events(cls, events: list[dict], allowed_types: frozenset[str]) -> list[dict]:
        normalized = []
        for index, item in enumerate(events, start=1):
            event_type = str(item.get("event_type") or "").strip()
            event_name = str(item.get("event_name") or "").strip()
            if not event_type or not event_name:
                raise ValueError(f"第{index}项履职事项需要填写事项类型和名称")
            if event_type not in allowed_types:
                raise ValueError(f"未知的履职事项类型：{event_type}")
            cls._validate_date_range(item.get("event_date"), item.get("event_end_date"), f"履职事项“{event_name}”时间")
            confidence = item.get("confidence")
            if confidence is not None:
                try:
                    confidence_value = float(confidence)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"履职事项“{event_name}”可信度必须在0到1之间") from exc
                if not 0 <= confidence_value <= 1:
                    raise ValueError(f"履职事项“{event_name}”可信度必须在0到1之间")
            status = str(item.get("verification_status") or "pending")
            if status not in {"verified", "pending", "excluded"}:
                raise ValueError(f"履职事项“{event_name}”核实状态无效")
            row = dict(item)
            row["event_type"] = event_type
            row["event_name"] = event_name
            row["verification_status"] = status
            for key in ("counterparty_ids", "related_transaction_ids", "source_document_ids", "normal_explanations"):
                row[key] = cls._identifier_list(row.get(key))
            if not any((
                row.get("event_date"), row.get("event_end_date"), row.get("project_name"),
                row.get("contract_id"), row.get("related_transaction_ids"),
            )):
                raise ValueError(f"履职事项“{event_name}”至少需要日期、项目、合同或关联流水中的一项依据")
            normalized.append(row)
        return normalized

    @classmethod
    def _validate_duty_event_entities(
        cls, conn, *, project_id: str, person_id: str, events: list[dict],
    ) -> None:
        known_people = {
            str(row[0]) for row in conn.execute(
                "SELECT id FROM project_people WHERE project_id = ?", (project_id,),
            ).fetchall()
        }
        known_companies = {
            str(row[0]) for row in conn.execute(
                "SELECT id FROM project_companies WHERE project_id = ?", (project_id,),
            ).fetchall()
        }
        historical_organizations: set[str] = set()
        historical_counterparties: set[str] = set()
        historical_rows = conn.execute(
            """SELECT organization_id, counterparty_ids_json
               FROM case_duty_events
               WHERE project_id = ? AND main_subject_id = ?""",
            (project_id, person_id),
        ).fetchall()
        for row in historical_rows:
            if row[0]:
                historical_organizations.add(str(row[0]))
            historical_counterparties.update(cls._identifier_list(cls._parse_json(row[1])))
        allowed_organizations = known_companies | historical_organizations
        allowed_counterparties = known_people | known_companies | historical_counterparties
        for event in events:
            event_name = str(event.get("event_name") or "未命名履职事项")
            organization_id = str(event.get("organization_id") or "").strip()
            if organization_id and organization_id not in allowed_organizations:
                raise ValueError(f"履职事项“{event_name}”的涉及单位不属于当前项目")
            unknown = [
                item for item in event.get("counterparty_ids", [])
                if str(item) not in allowed_counterparties
            ]
            if unknown:
                raise ValueError(
                    f"履职事项“{event_name}”包含不属于当前项目的涉及对象：{'、'.join(unknown)}"
                )

    @classmethod
    def _validate_profile_scope_entities(
        cls, conn, *, project_id: str, person_id: str, payload: dict,
    ) -> None:
        known_people = {
            str(row[0]) for row in conn.execute(
                "SELECT id FROM project_people WHERE project_id = ?", (project_id,),
            ).fetchall()
        }
        known_accounts = {
            str(row[0]) for row in conn.execute(
                "SELECT id FROM project_accounts WHERE project_id = ?", (project_id,),
            ).fetchall()
        }
        known_companies = {
            str(row[0]) for row in conn.execute(
                "SELECT id FROM project_companies WHERE project_id = ?", (project_id,),
            ).fetchall()
        }
        historical = {
            "related_person_ids": set(),
            "controlled_account_ids": set(),
            "controlled_company_ids": set(),
        }
        rows = conn.execute(
            """SELECT related_person_ids_json, controlled_account_ids_json,
                      controlled_company_ids_json
               FROM subject_enhanced_profiles
               WHERE project_id = ? AND person_id = ?""",
            (project_id, person_id),
        ).fetchall()
        for row in rows:
            for index, key in enumerate(historical):
                historical[key].update(cls._identifier_list(cls._parse_json(row[index])))
        if person_id in payload.get("related_person_ids", []):
            raise ValueError("主要对象不能同时作为自己的重点关系人")
        checks = (
            ("related_person_ids", known_people, "重点关系人"),
            ("controlled_account_ids", known_accounts, "明确控制账户"),
            ("controlled_company_ids", known_companies, "明确控制单位"),
        )
        for field, known, label in checks:
            allowed = known | historical[field]
            unknown = [item for item in payload.get(field, []) if item not in allowed]
            if unknown:
                raise ValueError(f"{label}包含不属于当前项目的对象：{'、'.join(unknown)}")

    @staticmethod
    def _json(value) -> str:
        return json.dumps(SubjectProfileService._as_list(value), ensure_ascii=False, sort_keys=True)

    @staticmethod
    def _list(value) -> list[dict]:
        return [item for item in (value or []) if isinstance(item, dict)]

    @staticmethod
    def _as_list(value) -> list:
        if value is None or value == "":
            return []
        return value if isinstance(value, list) else [value]

    @staticmethod
    def _identifier_list(value) -> list[str]:
        result = []
        for item in SubjectProfileService._as_list(value):
            if not isinstance(item, (str, int, float)):
                continue
            normalized = str(item).strip()
            if normalized and normalized not in result:
                result.append(normalized)
        return result

    @staticmethod
    def _parse_json(value):
        if not isinstance(value, str):
            return value
        if not value:
            return None
        try:
            return json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return None

    @staticmethod
    def _deserialize_profile(item: dict) -> dict:
        for source, target in (
            ("legal_status_tags_json", "legal_status_tags"),
            ("related_person_ids_json", "related_person_ids"),
            ("controlled_account_ids_json", "controlled_account_ids"),
            ("controlled_company_ids_json", "controlled_company_ids"),
            ("information_source_ids_json", "information_source_ids"),
        ):
            item[target] = SubjectProfileService._identifier_list(
                SubjectProfileService._parse_json(item.pop(source, None))
            )
        item["is_active"] = bool(item.get("is_active"))
        return item

    @staticmethod
    def _deserialize_event(item: dict) -> dict:
        for source, target in (
            ("counterparty_ids_json", "counterparty_ids"),
            ("related_transaction_ids_json", "related_transaction_ids"),
            ("source_document_ids_json", "source_document_ids"),
            ("normal_explanations_json", "normal_explanations"),
        ):
            parsed = SubjectProfileService._parse_json(item.pop(source, None))
            item[target] = (
                SubjectProfileService._as_list(parsed)
                if target == "normal_explanations"
                else SubjectProfileService._identifier_list(parsed)
            )
        return item


subject_profile_service = SubjectProfileService()

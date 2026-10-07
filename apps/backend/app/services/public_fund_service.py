class PublicFundService:
    """专项/集体资金只做严格语义识别，不使用“惠农”等容易出现在商户名的单词。"""

    EXPLICIT_PHRASES = (
        "财政拨款", "财政专户", "专项资金", "专项补助", "专项款",
        "村集体资金", "集体资金", "扶贫资金", "乡村振兴资金",
        "惠农补贴", "涉农补贴", "征地补偿", "拆迁补偿", "政府采购款",
        "救助金", "低保金", "社会救助", "国库支付",
    )
    GOVERNMENT_ENTITIES = (
        "财政局", "财政所", "人民政府", "国库", "农业农村局", "乡村振兴局",
        "村民委员会", "居民委员会", "街道办事处", "镇人民政府", "乡人民政府",
    )
    MIN_EXPLICIT_AMOUNT = 5000
    MIN_ENTITY_AMOUNT = 10000

    @staticmethod
    def suggest_fund_type(label: str) -> str:
        text = str(label or "")
        if any(word in text for word in ("征地", "拆迁", "补偿")):
            return "LAND_COMPENSATION"
        if "扶贫" in text:
            return "POVERTY_ALLEVIATION"
        if "乡村振兴" in text:
            return "RURAL_REVITALIZATION"
        if any(word in text for word in ("救助", "低保")):
            return "SOCIAL_ASSISTANCE"
        if any(word in text for word in ("惠农", "涉农")):
            return "AGRICULTURAL_SUBSIDY"
        if any(word in text for word in ("补贴", "补助")):
            return "SUBSIDY_FUNDS"
        if any(word in text for word in ("村集体", "集体资金")):
            return "COLLECTIVE_FUNDS"
        if "采购" in text:
            return "PROJECT_CONSTRUCTION_FUNDS"
        return "OTHER_SPECIAL_FUNDS"

    @staticmethod
    def suggest_fund_source(label: str) -> str:
        text = str(label or "").strip()
        return text[:-2] if text.endswith("转入") else ""

    def classify(self, item: dict) -> list[str]:
        if float(item.get("income_amount") or 0) <= 0:
            return []
        amount = float(item.get("income_amount") or 0)
        counterparty = str(item.get("counterparty_name") or "")
        summary = str(item.get("transaction_summary") or "")
        text = f"{counterparty} {summary}"
        phrases = [phrase for phrase in self.EXPLICIT_PHRASES if phrase in text]
        if phrases and amount >= self.MIN_EXPLICIT_AMOUNT:
            return phrases
        entities = [entity for entity in self.GOVERNMENT_ENTITIES if entity in counterparty]
        if entities and amount >= self.MIN_ENTITY_AMOUNT:
            return [f"{entities[0]}转入"]
        return []


public_fund_service = PublicFundService()

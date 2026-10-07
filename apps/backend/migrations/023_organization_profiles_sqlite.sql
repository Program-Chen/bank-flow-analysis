ALTER TABLE project_companies ADD COLUMN organization_type TEXT NOT NULL DEFAULT 'company';
ALTER TABLE project_companies ADD COLUMN supervising_department TEXT;
ALTER TABLE project_companies ADD COLUMN case_role TEXT;
ALTER TABLE project_companies ADD COLUMN economic_profile TEXT;
ALTER TABLE project_companies ADD COLUMN information_attribute TEXT NOT NULL DEFAULT 'inference';
ALTER TABLE project_companies ADD COLUMN source_text TEXT;
ALTER TABLE project_companies ADD COLUMN updated_at TEXT;

UPDATE project_companies
SET organization_type = CASE
    WHEN company_name LIKE '%人民政府%' OR company_name LIKE '%财政局%' OR company_name LIKE '%财政所%' OR company_name LIKE '%管理局%' THEN 'government'
    WHEN company_name LIKE '%村民委员会%' OR company_name LIKE '%居民委员会%' OR company_name LIKE '%村集体%' OR company_name LIKE '%社区%' THEN 'collective'
    WHEN company_name LIKE '%学校%' OR company_name LIKE '%医院%' OR company_name LIKE '%事业单位%' THEN 'institution'
    ELSE 'company'
END;

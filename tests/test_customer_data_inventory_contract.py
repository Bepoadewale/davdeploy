import re
from pathlib import Path

from davdeploy.customer_data_exports import DIRECT_TENANT_TABLES
from davdeploy.models import Base

INVENTORY = Path("docs/customer-data-inventory.md").read_text(encoding="utf-8")


def test_documented_workspace_data_tables_match_sqlalchemy_models():
    section = INVENTORY.split("## Directly tenant-scoped database records", 1)[1].split(
        "## Data outside the primary rows", 1
    )[0]
    section = section.split("The organization row itself is", 1)[0]
    documented = set(re.findall(r"`([a-z][a-z0-9_]*)`", section))
    documented.add("organizations")
    modeled = {
        table.name
        for table in Base.metadata.tables.values()
        if "organization_id" in table.c
    }
    modeled.add("organizations")

    assert documented == modeled
    assert DIRECT_TENANT_TABLES == modeled - {"organizations"}

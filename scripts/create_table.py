"""Provision the Blanket Run DynamoDB table and seed the last_bundle scenario.

Run manually when you are ready to provision a real AWS table:
    BLANKETRUN_TABLE=blanket-run AWS_REGION=ap-south-1 python scripts/create_table.py

Do NOT run automatically during local tests or CI.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from chalicelib import store_dynamo


def main():
    table_name = os.environ.get("BLANKETRUN_TABLE") or store_dynamo.DEFAULT_TABLE_NAME
    region = (
        os.environ.get("AWS_REGION")
        or os.environ.get("AWS_DEFAULT_REGION")
        or store_dynamo.DEFAULT_REGION
    )
    os.environ["BLANKETRUN_TABLE"] = table_name
    os.environ.setdefault("AWS_REGION", region)

    store_dynamo.init_db()
    print(f"Table '{table_name}' is ready in region '{region}' (PAY_PER_REQUEST, pk=S) and seeded with last_bundle.")


if __name__ == "__main__":
    main()

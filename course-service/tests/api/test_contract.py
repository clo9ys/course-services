import re
from pathlib import Path

import yaml
from fastapi import FastAPI

METHODS = {"get", "post", "put", "patch", "delete"}
CONTRACT = Path(__file__).resolve().parents[2] / "openapi.yaml"


def operations(paths: dict[str, dict[str, object]]) -> set[tuple[str, str]]:
    return {
        (method, re.sub(r"\{[^}]+\}", "{}", path))
        for path, item in paths.items()
        for method in item
        if method in METHODS and path.startswith("/api/")
    }


def test_app_implements_contract(app: FastAPI) -> None:
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    assert operations(app.openapi()["paths"]) == operations(contract["paths"])

"""Write the API's OpenAPI schema to docs/openapi.json.

Usage: python scripts/export_openapi.py [output_path]

The schema is generated from the FastAPI app itself, so it always matches the code.
Import it into Postman/Insomnia, or render it with any OpenAPI viewer.
"""
import json
import os
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ.setdefault('EMBEDDING_PROVIDER','hash')

from app.main import create_app  # noqa: E402


def main() -> None:
    output=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'docs'/'openapi.json'
    schema=create_app().openapi()
    output.write_text(json.dumps(schema,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    print(f'Wrote {len(schema["paths"])} paths to {output}')


if __name__=='__main__':
    main()

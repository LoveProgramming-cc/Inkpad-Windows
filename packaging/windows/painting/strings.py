from pathlib import Path
import json
from .. import i18n

strings=json.loads(Path(__file__).with_name("strings.json").read_text(encoding="utf-8"))

def tr(text):
    return strings.get(i18n.LANG,{}).get(text,i18n.tr(text))

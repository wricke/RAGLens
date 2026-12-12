import json
from importlib.resources import files


def asset(name: str) -> str:
    return files("raglens").joinpath(name).read_text(encoding="utf8")


def render_html(report: dict, *, interactive: bool = False) -> str:
    """Produce a self-contained HTML document. Escape script boundaries in user data."""
    data = json.dumps(report, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    health = report.get("mode") == "diagnose"
    template = (
        asset("health.html" if health else "template.html")
        .replace("/*CSS*/", asset("style.css") + (asset("health.css") if health else ""))
        .replace("/*APP*/", asset("health.js" if health else "app.js"))
    )
    return template.replace("__INTERACTIVE__", str(interactive).lower()).replace("__REPORT__", data)

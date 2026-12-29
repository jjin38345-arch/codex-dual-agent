"""Single manifest for the browser, the Sidecar and both MCP App views."""
from pathlib import Path

UI=Path(__file__).resolve().parent.parent/"ui"
SCRIPTS=["panel.js","sidebar.js","pairing.js","settings.js","workbench.js","tasks.js","chat.js","library.js","navigation.js"]
STYLES=["style.css","workspace.css","dialogs.css"]
ASSETS={"/":"index.html","/mark.svg":"mark.svg",**{"/"+s:s for s in SCRIPTS+STYLES}}


def validate(ui=UI):
    data=(ui/"index.html").read_text("utf8")
    for name in SCRIPTS+STYLES+["mark.svg","embed.js"]:
        if not (ui/name).is_file() or (name!="embed.js" and '"/'+name+'"' not in data):
            raise ValueError("面板缺少资源 "+name)
    return data

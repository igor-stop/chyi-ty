"""What the tools share about pages: properties, titles, fact statuses, relationships, picture folders."""
import json, re

MEDIA_DIRS = ("Scans", "Photos", "Portraits")
# a relationship and the properties that record it on the other person's page
MIRROR = {"father": ("children",), "mother": ("children",), "spouse": ("spouse",), "children": ("father", "mother")}


def properties(text):
    """The YAML block of a page. Obsidian drops the quotes when it rewrites a page, so they are optional."""
    m = re.match(r"---\n(.*?)\n---(\n|$)", text.replace("\r\n", "\n"), re.S)
    out, key = {}, None
    for line in m[1].split("\n") if m else []:
        if item := re.match(r"\s*- (.*)", line):
            if key and isinstance(out[key], list):
                out[key].append(unquote(item[1]))
        elif field := re.match(r"([\w-]+):(.*)", line):
            key = field[1]
            out[key] = unquote(field[2]) or []
    return out


def unquote(s):
    s = s.strip()
    return s[1:-1] if len(s) > 1 and s[0] == s[-1] and s[0] in "\"'" else s


def values(props, key):
    v = props.get(key, [])
    return v if isinstance(v, list) else [v]


def ids(props, role):
    return values(props, role + "_id")


def links(props, role):
    return [re.sub(r"^\[\[([^\]|]+).*", r"\1", v) for v in values(props, role)]


# the status of a fact as a person page says it
STATUS = {"proven": "✅ доведено", "evidence": "📄 є доказ, ще не звірено",
          "undocumented": "▫️ без документа", "assumption": "❔ припущення"}


def yaml(d):
    out = ["---"]
    for k, v in d.items():
        if v is None or v == "":
            continue
        if isinstance(v, list):
            if v:
                out.append(f"{k}:")
                out += [f"  - {json.dumps(x, ensure_ascii=False)}" for x in v]
        else:
            out.append(f"{k}: {json.dumps(v, ensure_ascii=False)}")
    return "\n".join(out + ["---", ""])


def safe(s):
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|#^\[\]]', " ", s)).strip(" .")

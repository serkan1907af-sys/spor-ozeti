#!/usr/bin/env python3
"""Haberleri RSS'ten çeker, (anahtar varsa) kısa özet yazdırır, docs/data/ altına yazar."""
import hashlib, html, json, os, re, sys, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "docs", "data")
UA = {"User-Agent": "Mozilla/5.0 (SporOzeti haber vitrini)"}
API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
MODEL = "claude-haiku-5-5"


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def clean(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def category(title):
    t = title.lower()
    if any(k in t for k in ("basketbol", "nba", "euroleague", "potanın")):
        return "basketbol"
    if any(k in t for k in ("voleybol", "sultanlar", "filenin")):
        return "voleybol"
    return "futbol"


def fetch_feed(feed, limit):
    req = urllib.request.Request(feed["url"], headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        root = ET.fromstring(r.read())
    out = []
    for it in root.iter("item"):
        title = clean(it.findtext("title"))
        link = (it.findtext("link") or "").strip()
        if not title or not link:
            continue
        try:
            when = parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone.utc)
        except Exception:
            when = datetime.now(timezone.utc)
        out.append({
            "id": hashlib.sha1(link.encode()).hexdigest()[:12],
            "title": title,
            "link": link,
            "source": feed["name"],
            "published": when.isoformat(),
            "text": clean(it.findtext("description"))[:600],
        })
        if len(out) >= limit:
            break
    return out


def summarize(item):
    """Kendi cümleleriyle 2 cümlelik özet. Anahtar yoksa boş döner."""
    if not API_KEY:
        return ""
    prompt = (
        "Aşağıdaki spor haberini kendi cümlelerinle, Türkçe, en fazla 2 kısa cümleyle özetle. "
        "Metinden cümle kopyalama. Sadece özeti yaz.\n\n"
        f"Başlık: {item['title']}\nMetin: {item['text']}"
    )
    body = json.dumps({
        "model": MODEL, "max_tokens": 200,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()
    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages", data=body,
        headers={"x-api-key": API_KEY, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            data = json.load(r)
        return clean(data["content"][0]["text"])
    except Exception as e:
        print("özet alınamadı:", e, file=sys.stderr)
        return ""


def find_photo(item, photos):
    hay = (item["title"] + " " + item["text"]).lower()
    for name, p in photos.items():
        if name.lower() in hay:
            return {"player": name, **p}
    return None


def guess_names(items, photos):
    """Haberlerde geçen, fotoğrafı olmayan olası oyuncu adları (Ad Soyad kalıbı)."""
    known = {n.lower() for n in photos}
    pat = re.compile(r"\b([A-ZÇĞİÖŞÜ][a-zçğıöşü]+(?:\s[A-ZÇĞİÖŞÜ][a-zçğıöşü]+)+)\b")
    count = {}
    for it in items:
        for m in set(pat.findall(it["title"])):
            if m.lower() not in known:
                count.setdefault(m, []).append(it["title"])
    rows = [{"name": n, "haber_sayisi": len(t), "ornek_baslik": t[0]} for n, t in count.items()]
    return sorted(rows, key=lambda r: -r["haber_sayisi"])[:30]


def main():
    cfg = load(os.path.join(ROOT, "feeds.json"), {"feeds": []})
    photos = load(os.path.join(ROOT, "docs", "photos", "photos.json"), {})
    old = {n["id"]: n for n in load(os.path.join(DATA, "news.json"), {}).get("items", [])}
    items, report = [], []
    for feed in cfg["feeds"]:
        try:
            got = fetch_feed(feed, cfg.get("max_per_feed", 8))
            items += got
            report.append({"kaynak": feed["name"], "durum": "ok", "haber": len(got)})
        except Exception as e:
            report.append({"kaynak": feed["name"], "durum": f"hata: {e}", "haber": 0})
    seen, uniq = set(), []
    for it in sorted(items, key=lambda x: x["published"], reverse=True):
        key = re.sub(r"\W+", "", it["title"].lower())[:60]
        if key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    uniq = uniq[: cfg.get("max_total", 40)]
    for it in uniq:
        prev = old.get(it["id"])
        it["summary"] = prev["summary"] if prev and prev.get("summary") else summarize(it)
        it["category"] = category(it["title"])
        it["photo"] = find_photo(it, photos)
        del it["text"]
    os.makedirs(DATA, exist_ok=True)
    with open(os.path.join(DATA, "news.json"), "w", encoding="utf-8") as f:
        json.dump({"updated": datetime.now(timezone.utc).isoformat(), "items": uniq},
                  f, ensure_ascii=False, indent=1)
    with open(os.path.join(DATA, "pending_photos.json"), "w", encoding="utf-8") as f:
        json.dump(guess_names(uniq, photos), f, ensure_ascii=False, indent=1)
    with open(os.path.join(DATA, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(json.dumps(report, ensure_ascii=False))
    if uniq == [] :
        sys.exit("hiç haber çekilemedi")


if __name__ == "__main__":
    main()

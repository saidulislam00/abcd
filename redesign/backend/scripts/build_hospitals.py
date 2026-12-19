"""Build data/hospitals.json from OpenStreetMap exports. Run by hand when refreshing the list.

Inputs, in the folder given as the only argument (Overpass API, area ISO3166-1=BD):
  bd.json     nwr[amenity~hospital|clinic] + nwr[healthcare~hospital|clinic|centre]; out center tags;
  admin.json  rel[boundary=administrative][admin_level~^(5|6)$]; out geom;   (districts, upazilas)

Only government facilities that provide maternal care are kept: upazila health complexes,
district / general hospitals, government medical college hospitals, Mother and Child Welfare
Centres, and the hospitals in EXTRA (checked by hand on OSM / Nominatim). A health complex whose
name contradicts the upazila it sits in is dropped: a wrong point could send a mother the wrong way.

    uv run python scripts/build_hospitals.py /path/to/osm-exports
"""

import difflib
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "data" / "hospitals.json"

# English OSM name -> (Bangla name, type). Government hospitals only.
CURATED = {
    # medical college hospitals
    "Dhaka Medical College Hospital": ("ঢাকা মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Sir Salimullah Medical College Mitford Hospital": ("স্যার সলিমুল্লাহ মেডিকেল কলেজ মিটফোর্ড হাসপাতাল", "medical_college"),
    "Shaheed Suhrawardi Medical College Hospital": ("শহীদ সোহরাওয়ার্দী মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Mugda Medical College Hospital": ("মুগদা মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Chittagong Medical College Hospital": ("চট্টগ্রাম মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Comilla Medical College Hospital": ("কুমিল্লা মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "M.A.G Osmani Medical College Hospital, Sylhet": ("এম এ জি ওসমানী মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Khulna Medical College Hospital": ("খুলনা মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Rangpur Medical College Hospital": ("রংপুর মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Faridpur Medical College Hospital": ("ফরিদপুর মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Dinajpur Medical College and Hospital": ("এম আব্দুর রহিম মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Cox's Bazar Medical College Hospital": ("কক্সবাজার মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Patuakhali Medical College Hospital": ("পটুয়াখালী মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Shaheed M. Munsur Ali Medical College & Hospital": ("শহীদ এম. মনসুর আলী মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Shaheed Tajuddin Ahmad Medical College Hospital": ("শহীদ তাজউদ্দীন আহমদ মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Bogura Medical College Hospital, Hospital": ("শহীদ জিয়াউর রহমান মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Tangail Medical College and Hospital": ("টাঙ্গাইল মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    "Mymensingh medical collage hospital": ("ময়মনসিংহ মেডিকেল কলেজ হাসপাতাল", "medical_college"),
    # district / general hospitals
    "Kurmitola General Hospital": ("কুর্মিটোলা জেনারেল হাসপাতাল", "district"),
    "Bagerhat Sadar Hospital": ("বাগেরহাট সদর হাসপাতাল", "district"),
    "Bandarban Sadar Hospital": ("বান্দরবান সদর হাসপাতাল", "district"),
    "Barguna General Hospital": ("বরগুনা জেনারেল হাসপাতাল", "district"),
    "Barisal General Hospital": ("বরিশাল জেনারেল হাসপাতাল", "district"),
    "Bhola General Hospital": ("ভোলা জেনারেল হাসপাতাল", "district"),
    "Brahmanbaria General Hospital": ("ব্রাহ্মণবাড়িয়া জেনারেল হাসপাতাল", "district"),
    "Chandpur Sadar Hospital": ("চাঁদপুর সদর হাসপাতাল", "district"),
    "Chapai Nawabganj General Hospital": ("চাঁপাইনবাবগঞ্জ জেনারেল হাসপাতাল", "district"),
    "Chuadanga General Hospital": ("চুয়াডাঙ্গা সদর হাসপাতাল", "district"),
    "Comilla General Hospital": ("কুমিল্লা জেনারেল হাসপাতাল", "district"),
    "Cox's Bazar Sadar Hospital": ("কক্সবাজার সদর হাসপাতাল", "district"),
    "Dinajpur General Hospital": ("দিনাজপুর জেনারেল হাসপাতাল", "district"),
    "Feni General Hospital": ("ফেনী জেনারেল হাসপাতাল", "district"),
    "Gaibandha General Hospital": ("গাইবান্ধা জেনারেল হাসপাতাল", "district"),
    "Gopalganj General Hospital": ("গোপালগঞ্জ জেনারেল হাসপাতাল", "district"),
    "Habiganj General Hospital": ("হবিগঞ্জ জেনারেল হাসপাতাল", "district"),
    "Jessore 250 bed General Hospital": ("যশোর ২৫০ শয্যা জেনারেল হাসপাতাল", "district"),
    "Jhalokati General Hospital": ("ঝালকাঠি সদর হাসপাতাল", "district"),
    "Jhenaidah Sadar Hospital": ("ঝিনাইদহ সদর হাসপাতাল", "district"),
    "Joypurhat General Hospital": ("জয়পুরহাট জেনারেল হাসপাতাল", "district"),
    "Khagrachari General Hospital": ("খাগড়াছড়ি সদর হাসপাতাল", "district"),
    "Khulna Sadar Hospital": ("খুলনা সদর হাসপাতাল", "district"),
    "Kishoreganj General Hospital কিশোরগঞ্জ সদর হাসপাতাল": ("কিশোরগঞ্জ সদর হাসপাতাল", "district"),
    "Kurigram General Hospital": ("কুড়িগ্রাম জেনারেল হাসপাতাল", "district"),
    "Kushtia General Hospital": ("কুষ্টিয়া জেনারেল হাসপাতাল", "district"),
    "Lalmonirhat General Hospital": ("লালমনিরহাট সদর হাসপাতাল", "district"),
    "Madaripur Sadar Hospital মাদারীপুর সদর হাসপাতাল": ("মাদারীপুর সদর হাসপাতাল", "district"),
    "Magura General Hospital": ("মাগুরা সদর হাসপাতাল", "district"),
    "Manikganj General Hospital": ("মানিকগঞ্জ জেনারেল হাসপাতাল", "district"),
    "Meherpur General Hospital": ("মেহেরপুর জেনারেল হাসপাতাল", "district"),
    "Moulvibaza Sadar Hospital": ("মৌলভীবাজার সদর হাসপাতাল", "district"),
    "Munshigonj General Hospital": ("মুন্সিগঞ্জ জেনারেল হাসপাতাল", "district"),
    "Naogaon General Hospital": ("নওগাঁ সদর হাসপাতাল", "district"),
    "Narail General Hospital": ("নড়াইল সদর হাসপাতাল", "district"),
    "Narayanganj General Hospital": ("নারায়ণগঞ্জ জেনারেল (ভিক্টোরিয়া) হাসপাতাল", "district"),
    "Narsingdi Sadar Hospital": ("নরসিংদী সদর হাসপাতাল", "district"),
    "Netrokona Sadar Hospital": ("নেত্রকোনা সদর হাসপাতাল", "district"),
    "Nilphamari General Hospital": ("নীলফামারী জেনারেল হাসপাতাল", "district"),
    "Pabna Sadar Hospital": ("পাবনা জেনারেল হাসপাতাল", "district"),
    "Panchagarh General Hospital": ("পঞ্চগড় সদর হাসপাতাল", "district"),
    "Patuakhali General Hospital": ("পটুয়াখালী জেনারেল হাসপাতাল", "district"),
    "Pirozpur General Hospital": ("পিরোজপুর জেলা হাসপাতাল", "district"),
    "Rajbari General Hospital": ("রাজবাড়ী সদর হাসপাতাল", "district"),
    "Rangamati Govt: Hospital": ("রাঙ্গামাটি জেনারেল হাসপাতাল", "district"),
    "Shariatpur General Hospital": ("শরীয়তপুর সদর হাসপাতাল", "district"),
    "Sherpur General Hospital": ("শেরপুর জেলা হাসপাতাল", "district"),
    "Sirajganj General Hospital": ("সিরাজগঞ্জ জেনারেল হাসপাতাল", "district"),
    "Sunamganj General Hospital": ("সুনামগঞ্জ সদর হাসপাতাল", "district"),
    "Thakurgaon General Hospital": ("ঠাকুরগাঁও জেনারেল হাসপাতাল", "district"),
    # Maternal and Child Health Training Institute (MCHTI), Azimpur
    "Azimpur Maternity Hospital": ("মাতৃসদন ও শিশু স্বাস্থ্য প্রশিক্ষণ প্রতিষ্ঠান (আজিমপুর মাতৃসদন)", "national"),
}

# Not in bd.json under a usable name; points checked on OSM / Nominatim, December 2026.
EXTRA = [
    ("rajshahi_mch", "রাজশাহী মেডিকেল কলেজ হাসপাতাল", "medical_college", 24.37080, 88.58600),
    ("sbmch_barishal", "শের-ই-বাংলা মেডিকেল কলেজ হাসপাতাল", "medical_college", 22.68647, 90.36174),
    ("satkhira_mch", "সাতক্ষীরা মেডিকেল কলেজ হাসপাতাল", "medical_college", 22.68992, 89.04681),
    ("natore_sadar", "নাটোর ২৫০ শয্যা জেলা সদর হাসপাতাল", "district", 24.40962, 88.98338),
    ("chattogram_general", "চট্টগ্রাম ২৫০ শয্যা জেনারেল হাসপাতাল", "district", 22.34120, 91.83813),
    ("bmu_shahbag", "বাংলাদেশ মেডিকেল বিশ্ববিদ্যালয় (বিএসএমএমইউ), শাহবাগ", "medical_college", 23.73870, 90.39380),
]

MCWC = re.compile(r"mother and child welfare|mcwc|মা ও শিশু কল্যাণ কেন্দ্র", re.I)
UHC = re.compile(r"upazill?a health complex|upzilla sastho complex|thana health complex|উপজেলা স্বাস্থ্য কমপ্লেক্স", re.I)
NOT_UHC = re.compile(r"office|veterin|livestock|union|buet|bibi|harun", re.I)


def load_polygons(path: Path) -> list[dict]:
    polys = []
    for e in json.loads(path.read_text(encoding="utf-8"))["elements"]:
        segs = []
        for m in e.get("members", []):
            g = m.get("geometry") or []
            if m.get("type") == "way" and m.get("role") in ("outer", "inner", ""):
                segs += [(g[i]["lon"], g[i]["lat"], g[i + 1]["lon"], g[i + 1]["lat"]) for i in range(len(g) - 1) if g[i] and g[i + 1]]
        if not segs:
            continue
        xs = [s[0] for s in segs] + [s[2] for s in segs]
        ys = [s[1] for s in segs] + [s[3] for s in segs]
        t = e["tags"]
        polys.append({
            "level": t["admin_level"],
            "bn": re.sub(r"\s*(পার্বত্য )?জেলা$|\s*উপজেলা$", "", t.get("name:bn") or t.get("name", "")).strip(),
            "en": re.sub(r"\s*(Hill )?(District|Upazila|Subdistrict)$", "", t.get("name:en", "")).strip(),
            "bbox": (min(xs), min(ys), max(xs), max(ys)),
            "segs": segs,
        })
    return polys


def _inside(p: dict, x: float, y: float) -> bool:
    a, b, c, d = p["bbox"]
    if not (a <= x <= c and b <= y <= d):
        return False
    hit = False  # even-odd ray casting over every boundary segment
    for x1, y1, x2, y2 in p["segs"]:
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def locate(polys: list[dict], lat: float, lon: float) -> tuple[dict | None, dict | None]:
    found = {}
    for p in polys:
        if p["level"] not in found and _inside(p, lon, lat):
            found[p["level"]] = p
    return found.get("5"), found.get("6")


def _same_place(en: str, names: str, upazila: dict) -> bool:
    if upazila["bn"] and upazila["bn"] in names:
        return True
    word = re.sub(r"[^a-z]", "", en.lower().split()[0]) if en.split() else ""
    if word in ("upazila", "upazilla", "emergency"):
        return True  # no place in the name: the polygon names it
    target = re.sub(r"[^a-z]", "", upazila["en"].lower().split()[0]) if upazila["en"] else ""
    return bool(target) and difflib.SequenceMatcher(None, word, target).ratio() >= 0.6


def _near(a: dict, b: dict, km: float) -> bool:
    return abs(a["lat"] - b["lat"]) * 111 < km and abs(a["lng"] - b["lng"]) * 102 < km


def build(src: Path) -> list[dict]:
    polys = load_polygons(src / "admin.json")
    rows = []
    for e in json.loads((src / "bd.json").read_text(encoding="utf-8"))["elements"]:
        t = e.get("tags", {})
        en = t.get("name:en") or t.get("name") or ""
        names = " ".join(v for k, v in t.items() if "name" in k)
        c = e.get("center") or e
        lat, lng = round(c["lat"], 5), round(c["lon"], 5)
        dist, upa = locate(polys, lat, lng)
        if en in CURATED:
            name, kind = CURATED[en]
        elif MCWC.search(names):
            name, kind = "মা ও শিশু কল্যাণ কেন্দ্র", "mcwc"
        elif UHC.search(names) and not NOT_UHC.search(names):
            if not upa or not _same_place(en, names, upa):
                continue
            bn = t.get("name:bn", "")
            name, kind = (bn if UHC.search(bn) else f"{upa['bn']} উপজেলা স্বাস্থ্য কমপ্লেক্স"), "uhc"
        else:
            continue
        if not dist:
            continue  # outside Bangladesh's districts: bad point
        # Big hospitals get the district only: boundary data near towns is not exact.
        area = f"{upa['bn']}, {dist['bn']}" if upa and kind in ("uhc", "mcwc") else dist["bn"]
        if kind == "mcwc":
            name = f"মা ও শিশু কল্যাণ কেন্দ্র, {(upa or dist)['bn']}"
        rows.append({"id": f"osm_{e['type'][0]}{e['id']}", "name": name, "type": kind, "area": area, "lat": lat, "lng": lng})
    for id_, name, kind, lat, lng in EXTRA:
        dist, upa = locate(polys, lat, lng)
        area = dist["bn"]
        rows.append({"id": id_, "name": name, "type": kind, "area": area, "lat": lat, "lng": lng})

    kept: list[dict] = []
    for r in rows:  # the same place mapped twice (building and site, old and new name)
        if not any(k["type"] == r["type"] and (k["name"] == r["name"] or _near(k, r, 0.4)) and _near(k, r, 3) for k in kept):
            kept.append(r)
    order = {"medical_college": 0, "national": 0, "district": 1, "mcwc": 2, "uhc": 3}
    return sorted(kept, key=lambda r: (r["area"].split(", ")[-1], order[r["type"]], r["name"]))


if __name__ == "__main__":
    data = build(Path(sys.argv[1]))
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(data), "facilities ->", OUT)

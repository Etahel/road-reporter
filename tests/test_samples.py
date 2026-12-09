"""The fictional sample files are valid, and get copied on the first start only."""
import json, shutil, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import ewidencja_core as R

project = Path(sys.argv[1])
s = Path(sys.argv[2]) / "samples"
shutil.rmtree(s, ignore_errors=True); s.mkdir()
fails = []
def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)

samples = project / "samples"
# 1. Sample files are consistent: every trip uses values from the lists, profile complete, odometer set
config = R.load_config(samples / "config" / "config.json")
choices = R.field_choices(config)
profile = R.load_profile(samples / "config" / "profile.json")
check(not R.missing_profile_fields(profile), "sample profile is complete")
check(all(isinstance(p, dict) and p.get("name") for p in config["places"]), "sample addresses are structured, with names")
check(all(b'"notes"' not in t.read_bytes() for t in (samples / "data").glob("*.json")), "samples have no 'notes' field")
tables = sorted((samples / "data").glob("*.json"))
check(any(t.name == "road_data.json" for t in tables), "default table road_data.json is among the samples")
for t in tables:
    table = R.load_table(t)
    bad = [(i, f) for i, r in enumerate(table["rows"], 1) for f in ("route_from", "route_to", "purpose") if r[f] not in choices[f]]
    check(table["rows"] and not bad, f"{t.name}: {len(table['rows'])} trips, all From/To/Purpose on the lists {bad or ''}")
    check(R.start_odometer(table["fields"]) > 0, f"{t.name}: start odometer set")

# 2. install_samples on a fake fresh clone
fake = s / "clone"
shutil.copytree(samples, fake / "samples")
R.USER_DIR, R.SAMPLES_DIR, R.CONFIG_FILE = fake, fake / "samples", fake / "config" / "config.json"
copied = R.install_samples()
check(sorted(p.relative_to(fake).as_posix() for p in copied) ==
      sorted("/".join(p.relative_to(samples).parts) for p in samples.rglob("*.json")), f"first start copies all samples ({len(copied)} files)")
check(json.loads((fake / "data" / "road_data.json").read_text(encoding="utf-8")) ==
      json.loads((samples / "data" / "road_data.json").read_text(encoding="utf-8")), "copies are identical to the samples")

(fake / "data" / "grudzien_2026.json").unlink()                    # user deleted a sample table
(fake / "config" / "profile.json").write_text('{"driver": "Real Me"}', encoding="utf-8")
check(R.install_samples() == [] and not (fake / "data" / "grudzien_2026.json").exists()
      and "Real Me" in (fake / "config" / "profile.json").read_text(encoding="utf-8"),
      "later starts copy nothing: deleted samples stay deleted, user files untouched")

(fake / "config" / "config.json").unlink()                         # config gone, but profile exists
R.install_samples()
check("Real Me" in (fake / "config" / "profile.json").read_text(encoding="utf-8") and (fake / "config" / "config.json").exists(),
      "seeding never overwrites an existing file")

# 3. Installed program (no samples/ bundled): the first start creates only EMPTY files
fresh = s / "fresh"
R.USER_DIR, R.SAMPLES_DIR = fresh, fresh / "no-samples-here"
R.CONFIG_FILE = fresh / "config" / "config.json"
R.PROFILE_FILE = fresh / "config" / "profile.json"
R.DATA_FILE = (fresh / "data" / "road_data.json").resolve()
check(R.install_samples() == [], "no samples folder: nothing copied")
config, profile, log = R.load_config(R.CONFIG_FILE), R.load_profile(R.PROFILE_FILE), R.load_table(R.DATA_FILE)
check(config == {"places": [], "purpose": []} and json.loads(R.CONFIG_FILE.read_text(encoding="utf-8")) == config,
      "fresh start: empty address and purpose lists")
check(not any(profile.values()) and R.missing_profile_fields(profile), "fresh start: empty profile (the app asks to fill it in)")
check(log["rows"] == [] and not any(log["fields"].values()), "fresh start: empty default log")

sys.exit(1 if fails else 0)

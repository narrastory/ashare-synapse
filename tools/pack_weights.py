"""Create a public deployment-only archive. No quotes, predictions, or datasets."""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __package__:
    from .verify import ROOT, load, verify_weights
else:
    from verify import ROOT, load, verify_weights


def package(out):
    verify_weights()
    source = ROOT / "ai_v2/manifest.json"
    paths = [source, ROOT/"LICENSE", ROOT/"LICENSE-DATA.md", ROOT/"results/model_size.json"]
    paths += [ROOT / k for k in load(source)["weights"]]
    paths += [ROOT/"ai/models/final"/p.name for p in paths if "reference" in p.parts]
    data = {}
    for path in paths:
        key = path.resolve().relative_to(ROOT).as_posix()
        if key not in {"LICENSE", "LICENSE-DATA.md", "ai_v2/manifest.json", "results/model_size.json"}:
            if (key.rsplit("/", 1)[0] not in {"ai/models/final", "ai_v2/models/final", "ai_v2/reference/models/final"}
                    or path.suffix not in {".txt", ".pt", ".json", ".cbm", ".ubj"}):
                raise ValueError(key)
        data[key] = path.read_bytes()
    hashes = {k: hashlib.sha256(b).hexdigest() for k, b in sorted(data.items())}
    data["WEIGHTS.sha256"] = "".join(f"{h}  {k}\n" for k, h in hashes.items()).encode()
    with ZipFile(out, "x") as z:
        for k, payload in sorted(data.items()):
            info = ZipInfo(k, date_time=(2026, 12, 25, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)
    with ZipFile(out) as z:
        if set(z.namelist()) != set(data) or any(z.read(k) != b for k, b in data.items()):
            raise ValueError("部署包校验失败")
    print(f"{hashlib.sha256(out.read_bytes()).hexdigest()}  {out.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="打包公开部署权重和许可，不包含行情与逐股预测。")
    parser.add_argument("output", type=Path)
    package(parser.parse_args().output)

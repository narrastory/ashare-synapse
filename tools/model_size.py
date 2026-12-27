"""Inspect deployed artifacts. This script only needs the inference dependencies."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def inspect():
    import torch
    import lightgbm as lgb
    import xgboost as xgb
    from catboost import CatBoost
    weights = json.loads((ROOT/"ai_v2/manifest.json").read_text(encoding="utf-8"))["weights"]
    values, trees = {}, {}
    for name in weights:
        p = ROOT / name
        if p.suffix == ".pt":
            obj = torch.load(p, map_location="cpu", weights_only=True)
            values[p.stem] = sum(v.numel() for v in obj.values())
        elif p.suffix == ".cbm":
            model = CatBoost()
            model.load_model(str(p))
            trees[p.stem] = model.tree_count_
        elif p.suffix == ".txt":
            trees[p.stem] = lgb.Booster(model_file=str(p)).num_trees()
        elif p.suffix == ".ubj":
            booster = xgb.Booster()
            booster.load_model(p)
            trees[p.stem] = len(booster.get_dump())
    return dict(networks=values, neural_parameters=sum(values.values()), ensembles=trees,
                tree_count=sum(trees.values()), deployment_files=len(weights),
                deployment_bytes=sum((ROOT/k).stat().st_size for k in weights))


if __name__ == "__main__":
    print(json.dumps(inspect(), indent=2))

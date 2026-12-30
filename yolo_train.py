"""Fine-tune the chest X-ray detector on a local YOLO-format dataset."""
import argparse
from datetime import datetime
from pathlib import Path

from utils.project_paths import RUNTIME_ROOT, local_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Dataset YAML. See config/chestx_det10.example.yaml.")
    parser.add_argument("--weights", type=Path, default=local_file("models/chestx10_v1.pt"))
    parser.add_argument("--device", default=None, help="Examples: cpu, 0, 0,1. Ultralytics selects the default.")
    parser.add_argument("--epochs", type=int, default=120)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--tune-iterations", type=int, default=0, help="Run optional hyperparameter search before training.")
    args = parser.parse_args()
    if not args.data.is_file():
        parser.error(f"未找到数据集配置 {args.data}。请参考 config/chestx_det10.example.yaml。")
    if not args.weights.is_file() or args.weights.suffix.lower() != ".pt":
        parser.error(f"请提供本地 .pt 权重文件，当前路径为 {args.weights}。")
    if args.epochs < 1 or args.batch < 1 or args.tune_iterations < 0:
        parser.error("epochs 和 batch 必须为正整数，tune-iterations 必须为非负整数。")

    from ultralytics import YOLO
    from ultralytics.utils import YAML

    run_root = RUNTIME_ROOT / ".local-run" / "yolo-training" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    run_root.mkdir(parents=True, exist_ok=False)
    settings = {
        "data": str(args.data.resolve()),
        "epochs": args.epochs,
        "batch": args.batch,
        "imgsz": 640,
        "device": args.device,
        "workers": 0,
        "patience": 25,
        "project": str(run_root),
    }
    weights = str(args.weights.resolve())
    tuned = {}
    if args.tune_iterations:
        YOLO(weights).tune(**settings, name="tune", iterations=args.tune_iterations)
        best = run_root / "tune" / "best_hyperparameters.yaml"
        if not best.is_file():
            raise RuntimeError(f"调优没有生成最佳超参数，请检查 {run_root / 'tune'}。")
        tuned = {key: value for key, value in YAML.load(best).items() if key not in settings and key != "name"}

    detector = YOLO(weights)
    detector.train(**settings, **tuned, name="train")
    print(f"训练权重位于 {detector.trainer.best}")


if __name__ == "__main__":
    main()

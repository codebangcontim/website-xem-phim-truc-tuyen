"""
Tầng 2 - Mô hình xếp hạng LightGBM Ranker và mốc so sánh Cây quyết định / SVM (Task C4).
Phụ trách: Trần Lê Quang Hữu - MSSV: N23DCCN024

Chức năng:
1. Huấn luyện `LGBMRanker` (Gradient Boosted Decision Trees cho Learning-to-Rank).
2. Huấn luyện 2 thuật toán nền tảng Chương 2 trên cùng tập dữ liệu:
   - Cây quyết định (`DecisionTreeRegressor`)
   - SVM (`SimpleImputer + StandardScaler + LinearSVR`)
3. Cung cấp hàm `rank(user, candidates)` trả về điểm xếp hạng VÀ mức đóng góp SHAP
   của từng đặc trưng (`predict(..., pred_contrib=True)`) để Thành viên B sinh câu lý do.
"""

from __future__ import annotations

import pickle
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC
from sklearn.tree import DecisionTreeRegressor

from ml.config import (
    DATA_DIR,
    DECISION_TREE_CONFIG,
    FEATURE_COLS,
    LGBM_RANKER_CONFIG,
    MODELS_DIR,
    SVM_CONFIG,
)


class CineMatchRanker:
    """Bộ xếp hạng Tầng 2 sử dụng LightGBM LambdaRank kèm giải thích SHAP."""

    def __init__(self, params: dict[str, Any] | None = None):
        self.params = dict(LGBM_RANKER_CONFIG)
        if params:
            self.params.update(params)
        self.feature_cols: list[str] = list(FEATURE_COLS)
        self.booster_: lgb.Booster | None = None

    def fit(self, ranking_df: pd.DataFrame, groups: np.ndarray | None = None) -> "CineMatchRanker":
        df = ranking_df.sort_values("user_id").reset_index(drop=True)
        if groups is None:
            groups = df.groupby("user_id", sort=False).size().to_numpy(dtype=np.int32)

        X = df[self.feature_cols]
        y = df["label"].to_numpy(dtype=np.int32)

        ranker = lgb.LGBMRanker(eval_at=[10], **self.params)
        ranker.fit(X, y, group=groups)
        self.booster_ = ranker.booster_
        return self

    def predict_scores(self, features_df: pd.DataFrame) -> np.ndarray:
        if self.booster_ is None:
            raise RuntimeError("Mô hình LightGBM chưa được huấn luyện hoặc nạp.")
        X = features_df[self.feature_cols]
        return np.asarray(self.booster_.predict(X), dtype=np.float64)

    def predict_with_contributions(
        self,
        features_df: pd.DataFrame,
    ) -> tuple[np.ndarray, list[dict[str, float]]]:
        """
        Trả về `(scores, contribs_list)`:
        - `scores`: điểm xếp hạng tương đối cho từng phim ứng viên.
        - `contribs_list`: danh sách dict `{tên_đặc_trưng: đóng_góp_SHAP}` cho từng phim
          (đã bỏ cột cuối là giá trị kỳ vọng cơ sở / bias của LightGBM).
        """
        if self.booster_ is None:
            raise RuntimeError("Mô hình LightGBM chưa được huấn luyện hoặc nạp.")
        X = features_df[self.feature_cols]
        scores = np.asarray(self.booster_.predict(X), dtype=np.float64)
        raw_contrib = np.asarray(self.booster_.predict(X, pred_contrib=True), dtype=np.float64)

        # LightGBM pred_contrib trả ma trận (n_samples, n_features + 1), cột cuối là base_value
        feat_contrib = raw_contrib[:, : len(self.feature_cols)]
        contribs_list = [
            {col: float(row[idx]) for idx, col in enumerate(self.feature_cols)}
            for row in feat_contrib
        ]
        return scores, contribs_list

    def rank_candidates_df(self, candidates_df: pd.DataFrame) -> list[dict[str, Any]]:
        """
        Xếp hạng bảng ứng viên (chứa `movie_id` + 8 cột `FEATURE_COLS`) và trả danh sách kết quả
        đầy đủ cho Backend (A) & module giải thích đề xuất `explain.py` (B).
        """
        if candidates_df.empty:
            return []

        scores, contribs = self.predict_with_contributions(candidates_df)
        movie_ids = candidates_df["movie_id"].astype(int).tolist()

        results = []
        for idx, mid in enumerate(movie_ids):
            item_contrib = contribs[idx]
            # Sắp xếp đặc trưng đóng góp dương giảm dần để B lấy ngay Top 1-2 lý do
            top_positive = sorted(
                ((k, v) for k, v in item_contrib.items() if v > 0),
                key=lambda kv: kv[1],
                reverse=True,
            )
            results.append(
                {
                    "movie_id": mid,
                    "score": float(scores[idx]),
                    "contribs": item_contrib,
                    "top_reasons": [k for k, _ in top_positive[:2]],
                }
            )

        results.sort(key=lambda item: item["score"], reverse=True)
        return results

    def feature_importances(self) -> dict[str, float]:
        """Trả về mức độ quan trọng đặc trưng theo tổng độ lợi thông tin (gain)."""
        if self.booster_ is None:
            raise RuntimeError("Mô hình LightGBM chưa được nạp.")
        gains = self.booster_.feature_importance(importance_type="gain")
        total = float(np.sum(gains)) or 1.0
        return {col: float(gains[i] / total) for i, col in enumerate(self.feature_cols)}

    def save(self, path: Path) -> Path:
        if self.booster_ is None:
            raise RuntimeError("Không có booster để lưu.")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.booster_.save_model(str(path))
        return path

    @staticmethod
    def load(path: Path) -> "CineMatchRanker":
        obj = CineMatchRanker()
        obj.booster_ = lgb.Booster(model_file=str(path))
        return obj


def build_decision_tree_baseline() -> Pipeline:
    """Thuật toán Chương 2: Cây quyết định (Pointwise) có điền khuyết median cho `collab_score`."""
    return Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("tree", DecisionTreeRegressor(**DECISION_TREE_CONFIG)),
        ]
    )


def build_svm_baseline() -> Pipeline:
    """
    Thuật toán Chương 2: SVM phân lớp biên cực đại (`LinearSVC` có `class_weight='balanced'`)
    kèm chuẩn hoá thang đo `StandardScaler` bắt buộc; dùng `decision_function` làm điểm xếp hạng.
    """
    return Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("svm", LinearSVC(class_weight="balanced", **SVM_CONFIG)),
        ]
    )


def train_and_save_all_rankers_v1() -> dict[str, Path]:
    """Huấn luyện và lưu `ranker_v1.txt`, `tree_v1.pkl`, `svm_v1.pkl` trên tập T2 (Task C4)."""
    train_path = DATA_DIR / "ranking_train_T2.parquet"
    ranking_df = pd.read_parquet(train_path).sort_values("user_id").reset_index(drop=True)
    groups = ranking_df.groupby("user_id", sort=False).size().to_numpy(dtype=np.int32)

    X = ranking_df[FEATURE_COLS]
    y_reg = ranking_df["label"].to_numpy(dtype=np.float32)
    y_cls = (ranking_df["label"].to_numpy(dtype=np.int32) >= 2).astype(np.int32)

    lgbm_ranker = CineMatchRanker().fit(ranking_df, groups=groups)
    lgbm_path = MODELS_DIR / "ranker_v1.txt"
    lgbm_ranker.save(lgbm_path)

    tree_model = build_decision_tree_baseline().fit(X, y_reg)
    tree_path = MODELS_DIR / "tree_v1.pkl"
    with open(tree_path, "wb") as f:
        pickle.dump(tree_model, f)

    svm_model = build_svm_baseline().fit(X, y_cls)
    svm_path = MODELS_DIR / "svm_v1.pkl"
    with open(svm_path, "wb") as f:
        pickle.dump(svm_model, f)

    print(
        f"[C4 - Rankers] Đã lưu LightGBM ({lgbm_path.name}), "
        f"DecisionTree ({tree_path.name}), SVM ({svm_path.name})."
    )
    return {"lightgbm": lgbm_path, "tree": tree_path, "svm": svm_path}


# Giao diện hàm cấp module phục vụ tích hợp nhanh với A và B
_DEFAULT_RANKER: CineMatchRanker | None = None


def rank(candidates_df: pd.DataFrame, model_path: Path | None = None) -> list[dict[str, Any]]:
    """Giao diện hàm `rank(candidates_df)` trả điểm + đóng góp đặc trưng SHAP."""
    global _DEFAULT_RANKER
    if _DEFAULT_RANKER is None or model_path is not None:
        _DEFAULT_RANKER = CineMatchRanker.load(model_path or (MODELS_DIR / "ranker_v1.txt"))
    return _DEFAULT_RANKER.rank_candidates_df(candidates_df)


if __name__ == "__main__":
    train_and_save_all_rankers_v1()

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, Tuple

import numpy as np
import pandas as pd
from django.conf import settings
from django.utils import timezone
from joblib import dump, load
from sklearn.cluster import KMeans
from sklearn.metrics import calinski_harabasz_score, davies_bouldin_score, silhouette_score
from sklearn.preprocessing import StandardScaler

from .models import Category


DATA_DIR = settings.BASE_DIR / 'data'
MODEL_DIR = settings.BASE_DIR / 'ml_artifacts'
MODEL_PATH = MODEL_DIR / 'kmeans_pipeline.joblib'

LEVEL_NAMES = {
    0: 'А — требует поддержки',
    1: 'Б — средний',
    2: 'В — уверенный',
    3: 'Г — продвинутый',
}

CATEGORY_SPECS = [
    (Category.FORMS, 'Формы', 'Форма', 10, 1),
    (Category.COLORS, 'Цвета', 'Цвет', 10, 1),
    (Category.COUNTING, 'Счёт', 'Счёт', 10, 3),
    (Category.MEMORY, 'Память', 'Память', 10, 1),
    (Category.LOGIC, 'Логика', 'Логика', 10, 1),
]

FEATURE_NAMES = ['Возраст', 'Формы', 'Цвета', 'Счёт', 'Память', 'Логика']
EXCEL_QUESTION_PREFIXES = {
    'Форма': Category.FORMS,
    'Цвет': Category.COLORS,
    'Счёт': Category.COUNTING,
    'Память': Category.MEMORY,
    'Логика': Category.LOGIC,
}


@dataclass(frozen=True)
class ModelStatus:
    exists: bool
    path: str
    created_at: str | None = None
    silhouette: float | None = None
    davies_bouldin: float | None = None
    calinski_harabasz: float | None = None
    error: str | None = None


def default_children_path() -> Path:
    return DATA_DIR / 'children_data.xlsx'


def question_category_from_excel_code(code: str) -> Category:
    for prefix, category in EXCEL_QUESTION_PREFIXES.items():
        if str(code).startswith(prefix + '_'):
            return category
    raise ValueError(f'Не удалось определить категорию для задания: {code}')


def max_score_for_excel_question(code: str) -> int:
    return 3 if question_category_from_excel_code(code) == Category.COUNTING else 1


def build_feature_frame(children_df: pd.DataFrame) -> pd.DataFrame:
    """
    Преобразует сырые ответы детей в признаки модели:
    возраст + проценты выполнения по 5 категориям.
    """
    missing_base = [col for col in ['Возраст'] if col not in children_df.columns]
    if missing_base:
        raise ValueError(f'В children_data.xlsx нет обязательных столбцов: {missing_base}')

    features = pd.DataFrame()
    features['Возраст'] = children_df['Возраст'].astype(float)

    for _category, ru_name, prefix, n_questions, max_score_per_question in CATEGORY_SPECS:
        cols = [f'{prefix}_{i}' for i in range(1, n_questions + 1)]
        missing = [col for col in cols if col not in children_df.columns]
        if missing:
            raise ValueError(f'В children_data.xlsx нет столбцов для категории {ru_name}: {missing}')
        max_score = n_questions * max_score_per_question
        features[ru_name] = children_df[cols].fillna(0).sum(axis=1) / max_score * 100

    return features[FEATURE_NAMES].round(4)


def train_model(children_path: str | Path | None = None, save: bool = True):
    """
    Обучает StandardScaler + KMeans(k=4) на Excel-файле детей.

    Кластеры переупорядочиваются по среднему общему баллу:
    0 = самый низкий уровень, 3 = самый высокий.
    """
    children_path = Path(children_path or default_children_path())
    if not children_path.exists():
        raise FileNotFoundError(f'Файл с детьми не найден: {children_path}')

    children_df = pd.read_excel(children_path)
    feature_frame = build_feature_frame(children_df)
    X_raw = feature_frame.to_numpy(dtype=float)

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_raw)

    kmeans = KMeans(
        n_clusters=4,
        init='k-means++',
        n_init=10,
        max_iter=500,
        random_state=42,
    )
    raw_labels = kmeans.fit_predict(X_scaled)

    labeled = feature_frame.copy()
    labeled['_raw_cluster'] = raw_labels
    labeled['_overall'] = labeled[['Формы', 'Цвета', 'Счёт', 'Память', 'Логика']].mean(axis=1)
    ordered_raw_clusters = labeled.groupby('_raw_cluster')['_overall'].mean().sort_values().index.tolist()
    remap = {int(raw): int(level) for level, raw in enumerate(ordered_raw_clusters)}
    level_labels = np.array([remap[int(raw)] for raw in raw_labels])

    profile_frame = feature_frame.copy()
    profile_frame['level'] = level_labels
    profiles = profile_frame.groupby('level')[FEATURE_NAMES].mean().round(2).to_dict(orient='index')
    sizes = {int(level): int((level_labels == level).sum()) for level in range(4)}

    metrics = {
        'silhouette': float(round(silhouette_score(X_scaled, level_labels), 4)),
        'davies_bouldin': float(round(davies_bouldin_score(X_scaled, level_labels), 4)),
        'calinski_harabasz': float(round(calinski_harabasz_score(X_scaled, level_labels), 2)),
    }

    bundle = {
        'scaler': scaler,
        'kmeans': kmeans,
        'remap': remap,
        'feature_names': FEATURE_NAMES,
        'level_names': LEVEL_NAMES,
        'metrics': metrics,
        'profiles': profiles,
        'sizes': sizes,
        'created_at': timezone.now().isoformat(),
        'children_path': str(children_path),
        'children_count': int(len(children_df)),
    }

    if save:
        MODEL_DIR.mkdir(parents=True, exist_ok=True)
        dump(bundle, MODEL_PATH)

    enriched_children = children_df.copy()
    enriched_children['Кластер'] = level_labels
    enriched_children['Уровень'] = [LEVEL_NAMES[int(level)] for level in level_labels]
    for name in FEATURE_NAMES[1:]:
        enriched_children[f'Балл_{name}'] = feature_frame[name]

    return bundle, feature_frame, enriched_children


def load_model_bundle():
    if MODEL_PATH.exists():
        return load(MODEL_PATH)
    return train_model(save=True)[0]


def predict_level_by_model(age: int, percentages: Dict[Category, float]) -> int:
    bundle = load_model_bundle()
    ordered_scores = [
        float(percentages[Category.FORMS]),
        float(percentages[Category.COLORS]),
        float(percentages[Category.COUNTING]),
        float(percentages[Category.MEMORY]),
        float(percentages[Category.LOGIC]),
    ]
    features = np.array([[float(age), *ordered_scores]], dtype=float)
    scaled = bundle['scaler'].transform(features)
    raw_label = int(bundle['kmeans'].predict(scaled)[0])
    return int(bundle['remap'][raw_label])


def get_model_status() -> ModelStatus:
    if not MODEL_PATH.exists():
        return ModelStatus(exists=False, path=str(MODEL_PATH))
    try:
        bundle = load(MODEL_PATH)
        metrics = bundle.get('metrics', {})
        return ModelStatus(
            exists=True,
            path=str(MODEL_PATH),
            created_at=bundle.get('created_at'),
            silhouette=metrics.get('silhouette'),
            davies_bouldin=metrics.get('davies_bouldin'),
            calinski_harabasz=metrics.get('calinski_harabasz'),
        )
    except Exception as exc:  # pragma: no cover — диагностический путь
        return ModelStatus(exists=False, path=str(MODEL_PATH), error=str(exc))

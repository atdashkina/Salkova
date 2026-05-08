from pathlib import Path

from django.core.management.base import BaseCommand

from assessments.ml import default_children_path, train_model


class Command(BaseCommand):
    help = 'Обучает K-Means модель по children_data.xlsx и сохраняет scaler + модель в ml_artifacts.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--children',
            default=str(default_children_path()),
            help='Путь к children_data.xlsx.',
        )

    def handle(self, *args, **options):
        children_path = Path(options['children'])
        bundle, _features, _enriched = train_model(children_path=children_path, save=True)
        metrics = bundle['metrics']
        self.stdout.write(self.style.SUCCESS('ML-модель обучена и сохранена.'))
        self.stdout.write(f'Файл данных: {children_path}')
        self.stdout.write(f'Детей в обучении: {bundle["children_count"]}')
        self.stdout.write(f'Silhouette Score: {metrics["silhouette"]}')
        self.stdout.write(f'Davies-Bouldin Index: {metrics["davies_bouldin"]}')
        self.stdout.write(f'Calinski-Harabasz Index: {metrics["calinski_harabasz"]}')
        self.stdout.write('Размеры уровней:')
        for level, size in bundle['sizes'].items():
            self.stdout.write(f'  {level} — {bundle["level_names"][level]}: {size}')

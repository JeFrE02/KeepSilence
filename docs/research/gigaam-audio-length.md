# GigaAM-v3: есть ли предел 25 секунд при локальном запуске

Проверено 2026-12-03 по исходникам, карточкам моделей и ответам разработчиков. Код не запускался. Пометка **«Вывод»** означает моё заключение, а не слова источника.

## Короткий ответ

- **Предел 25 с есть и локально, но это проверка в официальном коде, а не свойство «облака».** Метод `transcribe()` не обрезает запись, а выдаёт ошибку.
- **Причина проверки, по словам разработчиков, — обучение на записях до 25 с.** На гораздо более длинных возможны потеря качества и рост расхода памяти.
- **В onnx-asr такой проверки нет.** Для длинных записей он советует VAD (поиск пауз в речи).
- **Диктовать дольше 25 с можно.** Короткую запись распознавать целиком после отпускания клавиши, длинную — делить по паузам и склеивать текст.
- **v3 уже не последняя версия.** 27 ноября 2026 в официальный репозиторий добавлена GigaAM-v4 с русским и английским, её стоит рассмотреть до выбора модели.

## 1. Где именно стоит предел

| Код | Предел | Если превышен |
| --- | --- | --- |
| [Hugging Face, v3 `e2e_rnnt`](https://huggingface.co/ai-sage/GigaAM-v3/blob/7655ad717f8122257385bb4b2f373db3697e8680/modeling_gigaam.py#L31) | 25 с | [`ValueError`](https://huggingface.co/ai-sage/GigaAM-v3/blob/7655ad717f8122257385bb4b2f373db3697e8680/modeling_gigaam.py#L1249-L1250) |
| [GitHub до выхода v4](https://github.com/salute-developers/GigaAM/blob/7447938d791c4f3e643386ee22c33777004293a5/gigaam/model.py#L13) | 25 с | [`ValueError`](https://github.com/salute-developers/GigaAM/blob/7447938d791c4f3e643386ee22c33777004293a5/gigaam/model.py#L135-L136) |
| [GitHub сейчас](https://github.com/salute-developers/GigaAM/blob/e9bbf2e773eedd217c6f0d3b89b9728c41332b7d/gigaam/model.py#L22) | 30 с, для v3 тоже | [`ValueError`](https://github.com/salute-developers/GigaAM/blob/e9bbf2e773eedd217c6f0d3b89b9728c41332b7d/gigaam/model.py#L95-L96) |

Текст ошибки: `Too long wav file, use 'transcribe_longform' method.`

## 2. Откуда он взялся

**Что говорят источники**

- Обучение: «during training we used audio files up to 25 seconds»; для гораздо более длинных записей возможна потеря качества и нужно больше памяти ([разработчик, ноябрь 2025](https://github.com/salute-developers/GigaAM/issues/41#issuecomment-3559599571)). В 2024 году о первых моделях говорили «до 30 секунд» ([ответ](https://github.com/salute-developers/GigaAM/issues/2#issuecomment-2160138353)).
- Внимание: опубликованные модели обучены смотреть на всю запись сразу, поэтому длинное аудио советуют делить на куски, близкие по длине к обучающим ([разработчик, май 2026](https://github.com/salute-developers/GigaAM/issues/70#issuecomment-4372753044)).
- Архитектура: таблица позиций в v3 рассчитана на [5000 шагов](https://huggingface.co/ai-sage/GigaAM-v3/blob/7655ad717f8122257385bb4b2f373db3697e8680/config.json). Пользователь получил ошибку на [5082 шагах](https://github.com/salute-developers/GigaAM/issues/41).

**Вывод.** Один шаг равен 40 мс (сдвиг 10 мс, сжатие в 4 раза), значит, жёсткий предел архитектуры — около 200 с. Порог 25 с — защита от работы вне обучающих длин. Секундой больше — не катастрофа, но точных замеров потери качества для v3 нет.

## 3. Официальный способ для длинных записей

Метод называется `transcribe_longform()`: находит речь, режет запись и распознаёт куски по отдельности.

| | v3 с Hugging Face и GitHub до v4 | GitHub сейчас |
| --- | --- | --- |
| VAD | [pyannote/segmentation-3.0](https://github.com/salute-developers/GigaAM/blob/7447938d791c4f3e643386ee22c33777004293a5/gigaam/vad_utils.py) | [собственный GigaAM VAD](https://github.com/salute-developers/GigaAM/blob/e9bbf2e773eedd217c6f0d3b89b9728c41332b7d/gigaam/vad_utils.py) |
| Куски | обычно 15–22 с, не больше 30 с | не больше 30 с, разрез по паузам |
| Зависимости | `pyannote.audio` и [другие](https://github.com/salute-developers/GigaAM/blob/7447938d791c4f3e643386ee22c33777004293a5/pyproject.toml) | [отдельного набора нет](https://github.com/salute-developers/GigaAM/blob/e9bbf2e773eedd217c6f0d3b89b9728c41332b7d/pyproject.toml); PyTorch нужен |
| Токен Hugging Face | [нужен](https://github.com/salute-developers/GigaAM/blob/7447938d791c4f3e643386ee22c33777004293a5/README.md#model-inference), плюс согласие с условиями pyannote | не нужен: VAD [скачивается с сервера GigaAM](https://github.com/salute-developers/GigaAM/blob/e9bbf2e773eedd217c6f0d3b89b9728c41332b7d/gigaam/__init__.py) |

В GitHub-версии до v4 токен нужен только для скачивания, если модели pyannote ещё нет на диске. Код с Hugging Face [требует его при первой загрузке VAD в каждом запуске](https://huggingface.co/ai-sage/GigaAM-v3/blob/7655ad717f8122257385bb4b2f373db3697e8680/modeling_gigaam.py#L286-L291).

## 4. Что с onnx-asr

- В [коде GigaAM](https://github.com/istupakov/onnx-asr/blob/bfb74a81f8c0e8d695f046ce5b6df40c619ef43d/src/onnx_asr/models/gigaam.py) и общем коде распознавания проверки на 25 с нет.
- Документация: большинство моделей справляется с 30 с; это ориентир, а не строгий предел, более длинные записи могут работать ([источник](https://github.com/istupakov/onnx-asr/blob/bfb74a81f8c0e8d695f046ce5b6df40c619ef43d/docs/troubleshooting.md?plain=1#L8)). Отдельного числа для GigaAM-v3 нет.
- Исключение: при запуске через TensorRT профиль по умолчанию рассчитан на 30 с, это [настраивается](https://github.com/istupakov/onnx-asr/blob/bfb74a81f8c0e8d695f046ce5b6df40c619ef43d/docs/usage.md?plain=1#L151).
- VAD на выбор: [Silero или pyannote](https://github.com/istupakov/onnx-asr/blob/bfb74a81f8c0e8d695f046ce5b6df40c619ef43d/docs/usage.md?plain=1#L218-L221). Кусок по умолчанию — [до 20 с](https://github.com/istupakov/onnx-asr/blob/bfb74a81f8c0e8d695f046ce5b6df40c619ef43d/src/onnx_asr/vad.py#L62).

## 5. Что это значит для диктовки

Это **вывод** из найденного выше:

1. Клавиша отпущена, запись не длиннее 25 с: распознать целиком.
2. Запись длиннее: включить Silero в onnx-asr (`load_vad("silero")` и `.with_vad(...)`), затем склеить куски через пробел.
3. Параллельное распознавание во время речи для первой версии не нужно.

Что проверить на своих записях: VAD в onnx-asr по умолчанию режет даже на очень коротких паузах, а речь без пауз длиннее 20 с — [ровно по времени](https://github.com/istupakov/onnx-asr/blob/bfb74a81f8c0e8d695f046ce5b6df40c619ef43d/src/onnx_asr/vad.py#L67-L82), возможно, посреди слова. Это может портить пунктуацию и слова на стыках. Первое смягчается увеличением `min_silence_duration_ms`.

## 6. Новые версии и английский

| Модель | Когда | Языки по официальным данным |
| --- | --- | --- |
| [GigaAM-v3](https://huggingface.co/ai-sage/GigaAM-v3) | ноябрь 2025 | обучена на русской речи; в метаданных карточки указан и `en`, но результатов для английского там нет |
| [GigaAM Multilingual](https://github.com/salute-developers/GigaAM#latest-news) | лето 2026 | в том числе русский; качество английского названо умеренным |
| [GigaAM-v4](https://huggingface.co/ai-sage/GigaAM-v4) | ноябрь 2026 | русский и английский |
| [GigaAM-Multilingual-v2](https://huggingface.co/ai-sage/GigaAM-Multilingual-v2) | ноябрь 2026 | 21 язык, включая русский и английский |

- По замерам Sber средняя ошибка на русском у v4 RNN-T — 5,99 % против 9,51 % у v3; на наборе с IT-терминами — 5,07 % против 15,27 % ([карточка v4](https://huggingface.co/ai-sage/GigaAM-v4)).
- Поддержка v4 в onnx-asr есть на GitHub, но [ещё не вошла в выпуск](https://huggingface.co/istupakov/gigaam-v4-onnx). В последнем выпуске на [PyPI](https://pypi.org/project/onnx-asr/), 0.12.0, есть v3.

## Что подтвердить не удалось

- Насколько падает качество v3 на 30, 60 или 120 с: официальных замеров не найдено.
- Действует ли предел около 200 с в готовых ONNX-файлах v3: файлы не проверялись.
- Сколько видеопамяти нужно для длинной записи на RTX 3060: не измерялось.
- Смешение русского и английского **в одной фразе**: официальные источники называют v4 двуязычной, но прямого обещания или отдельного теста на такую речь не найдено.

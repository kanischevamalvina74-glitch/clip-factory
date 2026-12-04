"""Минимальная часть OpenVoice V2 (только конвертер тембра), без текста, whisper и водяных знаков.

Источник: https://github.com/myshell-ai/OpenVoice, коммит 74a1d147b17a8c3092dd5430504bd83ef6c7eb23,
файлы commons, models, attentions, modules, transforms, utils, mel_processing из пакета openvoice.
Изменено: импорты сделаны относительными; librosa импортируется лениво (конвертеру не нужен).
Лицензия MIT — см. LICENSE в этой папке.
"""

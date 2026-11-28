"""kojalit — 한일 직역 번역기 (Korean ⇄ Japanese literal translator)."""

__version__ = "0.1.0"


def __getattr__(name):  # 무거운 형태소 분석기는 필요할 때만 로드
    if name in ("Translator", "translate"):
        from . import translator

        return getattr(translator, name)
    raise AttributeError(name)

from dataclasses import dataclass


@dataclass(frozen=True)
class SpeechCapabilities:
    speech_to_text: str
    text_to_speech: str
    browser_supported: bool


def get_speech_capabilities() -> SpeechCapabilities:
    return SpeechCapabilities(
        speech_to_text="browser Web Speech API",
        text_to_speech="browser SpeechSynthesis API",
        browser_supported=True,
    )

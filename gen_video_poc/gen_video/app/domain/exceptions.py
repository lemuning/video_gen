class GenVideoError(Exception):
    """项目统一异常基类"""


class ConfigError(GenVideoError):
    pass


class LLMResponseError(GenVideoError):
    pass


class VideoSubmitError(GenVideoError):
    pass


class VideoTaskError(GenVideoError):
    pass


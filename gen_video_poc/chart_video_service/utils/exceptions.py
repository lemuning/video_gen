class VideoAgentException(Exception):
    """基础异常"""
    pass


class VLGenerateException(VideoAgentException):
    """VL生成失败"""
    pass


class VideoSubmitException(VideoAgentException):
    """视频任务提交失败"""
    pass


class VideoTaskFailedException(VideoAgentException):
    """视频任务执行失败"""
    pass
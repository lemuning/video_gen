class VideoAgentException(Exception):
    pass

class VLGenerateException(VideoAgentException):
    pass

class VideoSubmitException(VideoAgentException):
    pass

class VideoTaskFailedException(VideoAgentException):
    pass
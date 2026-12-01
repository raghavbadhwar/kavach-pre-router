"""Public errors carry a fixed code and never upstream or input text."""


class GatewayError(Exception):
    def __init__(self, status: int, code: str):
        self.status = status
        self.code = code
        super().__init__(code)

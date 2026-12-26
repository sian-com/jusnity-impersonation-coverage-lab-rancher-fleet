class Refused(Exception):
    """依頼を断る。status はそのまま HTTP の状態コードになる。"""

    def __init__(self, status, error, **detail):
        super().__init__(error)
        self.status = status
        self.body = {"error": error, **detail}

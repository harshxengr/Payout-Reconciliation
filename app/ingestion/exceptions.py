class CSVValidationError(ValueError):
    def __init__(self, row_number: int, message: str):
        self.row_number = row_number
        self.message = message

        super().__init__(f"Row {row_number}: {message}")
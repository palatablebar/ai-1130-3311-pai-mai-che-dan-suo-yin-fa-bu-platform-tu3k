from .algorithm import calculate, review
from .contracts import STAGE, StageInputError, decode, inventory
from ..receipt import digest


def _read(values, collect):
    request = decode(values)
    try:
        output = calculate(request)
        if not collect:
            return output
        raw = request.model_dump(mode="json")
        return dict(
            stage=STAGE,
            inputs=sorted(raw),
            outputs=sorted(output),
            data=output,
            input_sha256=digest(raw),
            output_sha256=digest(output),
            observations=review(request, output),
        )
    except (KeyError, TypeError, ValueError, ArithmeticError) as error:
        detail = str(error.args[0]) if isinstance(error, KeyError) else str(error)
        raise StageInputError(
            [dict(field="business_data", kind="invalid_value", detail=detail)]
        ) from error


def execute(values: dict) -> dict:
    return _read(values, False)


def inspect(values: dict) -> dict:
    return _read(values, True)


schema = inventory

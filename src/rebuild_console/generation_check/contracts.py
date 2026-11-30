from collections.abc import Mapping
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    JsonValue,
    StrictBool,
    StrictInt,
    StrictStr,
    ValidationError,
    model_validator,
)


from typing_extensions import NotRequired, TypedDict


POLICY = "覆核受保护拍品，剔除已撤拍后计算非预期漏检比例并显示新增拍品。"
STAGE = "generation_check"


class GenerationCheck(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    lot_postings: dict[str, JsonValue]
    public_lots: list[StrictStr]
    live_ids: list[StrictStr]
    tombstones: list[StrictStr]
    max_loss: float
    protected_lots: list[StrictStr]

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if any(not isinstance(hits, list) for hits in self.lot_postings.values()):
            raise ValueError("拍品倒排不是关联数组")
        if any(not lot.strip() for lot in self.protected_lots):
            raise ValueError("受保护拍品清单有空拍品号")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        self.stage = STAGE
        self.fields = fields
        super().__init__(f"{STAGE} 输入无效：" + "、".join(field["field"] for field in fields))


def decode(values: Mapping) -> GenerationCheck:
    try:
        return GenerationCheck.model_validate(values)
    except ValidationError as error:
        issues = []
        for failure in error.errors(include_input=False, include_context=False, include_url=False):
            key = ".".join(str(piece) for piece in failure["loc"])
            issues.append({"field": key, "kind": failure["type"]})
        raise StageInputError(issues) from error


def inventory() -> dict:
    model = GenerationCheck.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )

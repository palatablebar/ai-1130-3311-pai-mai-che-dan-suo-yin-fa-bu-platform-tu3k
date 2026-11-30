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


POLICY = "最高版是唯一活跃版本，等版公告出现冲突必须隔离拍品。"
STAGE = "lot_tombstones"


class VisibleLotEventsRow(TypedDict):
    edition: StrictInt
    lot: StrictStr
    name: StrictStr
    received: NotRequired[StrictInt]
    scope: StrictStr
    state: StrictStr
    valid: NotRequired[StrictInt]


class LotTombstones(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    visible_lot_events: list[VisibleLotEventsRow]

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if any(not entry["lot"].strip() for entry in self.visible_lot_events):
            raise ValueError("撤拍和改版须能关联拍品")
        if len(self.visible_lot_events) > 100_000:
            raise ValueError("请按拍卖专场拆分目录更新")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        self.stage = STAGE
        self.fields = fields
        super().__init__(f"{STAGE} 输入无效：" + "、".join(field["field"] for field in fields))


def decode(values: Mapping) -> LotTombstones:
    try:
        return LotTombstones.model_validate(values)
    except ValidationError as error:
        issues = []
        for failure in error.errors(include_input=False, include_context=False, include_url=False):
            key = ".".join(str(piece) for piece in failure["loc"])
            issues.append({"field": key, "kind": failure["type"]})
        raise StageInputError(issues) from error


def inventory() -> dict:
    model = LotTombstones.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )

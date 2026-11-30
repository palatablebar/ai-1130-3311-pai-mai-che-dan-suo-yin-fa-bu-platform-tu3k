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


POLICY = "拍品事件在接收与生效均达水位时入代。对拍品、版本及公告内容稳定排序。"
STAGE = "auction_ingress"


class CatalogEventsRow(TypedDict):
    edition: StrictInt
    lot: StrictStr
    name: StrictStr
    received: StrictInt
    scope: StrictStr
    state: StrictStr
    valid: StrictInt


class AuctionIngress(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    catalog_events: list[CatalogEventsRow]
    frozen_at: StrictInt

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if self.frozen_at < 0:
            raise ValueError("公告水位错误")
        if any(event["received"] < 0 or event["valid"] < 0 for event in self.catalog_events):
            raise ValueError("拍卖公告时点不得为负")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        self.stage = STAGE
        self.fields = fields
        super().__init__(f"{STAGE} 输入无效：" + "、".join(field["field"] for field in fields))


def decode(values: Mapping) -> AuctionIngress:
    try:
        return AuctionIngress.model_validate(values)
    except ValidationError as error:
        issues = []
        for failure in error.errors(include_input=False, include_context=False, include_url=False):
            key = ".".join(str(piece) for piece in failure["loc"])
            issues.append({"field": key, "kind": failure["type"]})
        raise StageInputError(issues) from error


def inventory() -> dict:
    model = AuctionIngress.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )

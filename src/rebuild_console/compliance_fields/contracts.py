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


POLICY = "披露裁剪发生在索引前，标准词及同义词共同写入单拍品去重倒排。"
STAGE = "compliance_fields"


class SaleableLotsRow(TypedDict):
    edition: StrictInt
    lot: StrictStr
    name: StrictStr
    scope: StrictStr
    state: StrictStr


class ComplianceFields(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    saleable_lots: list[SaleableLotsRow]
    disclosure: list[StrictStr]
    synonyms: dict[str, JsonValue]

    @model_validator(mode="after")
    def check_business_contract(self) -> Self:
        if any(not isinstance(words, list) for words in self.synonyms.values()):
            raise ValueError("每个拍品词条须标记替代词数组")
        if len(set(self.disclosure)) > 16:
            raise ValueError("披露等级配置超出索引范围")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        self.stage = STAGE
        self.fields = fields
        super().__init__(f"{STAGE} 输入无效：" + "、".join(field["field"] for field in fields))


def decode(values: Mapping) -> ComplianceFields:
    try:
        return ComplianceFields.model_validate(values)
    except ValidationError as error:
        issues = []
        for failure in error.errors(include_input=False, include_context=False, include_url=False):
            key = ".".join(str(piece) for piece in failure["loc"])
            issues.append({"field": key, "kind": failure["type"]})
        raise StageInputError(issues) from error


def inventory() -> dict:
    model = ComplianceFields.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )

from decimal import Decimal
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, model_validator

Nome = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
ID = Annotated[int, Field(gt=0, le=4294967295, strict=True)]
Quantidade = Annotated[int, Field(gt=0, le=4294967295, strict=True)]
Estoque = Annotated[int, Field(ge=0, le=4294967295, strict=True)]
Preco = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2, allow_inf_nan=False)]
SituacaoProduto = Literal['ATIVO', 'INATIVO']

class Entrada(BaseModel):
    model_config = ConfigDict(extra='forbid')

class ClienteCriar(Entrada):
    nome: Nome
    email: Annotated[EmailStr, Field(max_length=254)]

class ProdutoCriar(Entrada):
    nome: Nome
    preco_atual: Preco
    estoque: Estoque = 0
    situacao: SituacaoProduto = 'ATIVO'

class ProdutoAlterar(Entrada):
    nome: Nome | None = None
    preco_atual: Preco | None = None
    situacao: SituacaoProduto | None = None

    @model_validator(mode='after')
    def validar_patch(self):
        dados = self.model_dump(exclude_unset=True)
        if not dados or any(valor is None for valor in dados.values()):
            raise ValueError('Informe pelo menos um campo e nao envie null')
        return self

class PedidoCriar(Entrada):
    id_cliente: ID

class ItemCriar(Entrada):
    id_produto: ID
    quantidade: Quantidade

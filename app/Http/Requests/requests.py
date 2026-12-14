from pydantic import EmailStr, Field, model_validator
from velora import FormRequest


class RegisterRequest(FormRequest):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: str = Field(min_length=6)
    password_confirmation: str

    @model_validator(mode="after")
    def check_passwords_match(self):
        if self.password != self.password_confirmation:
            raise ValueError("The password confirmation does not match.")
        return self


class LoginRequest(FormRequest):
    email: EmailStr
    password: str


class StorePostRequest(FormRequest):
    title: str = Field(min_length=3, max_length=150)
    body: str = Field(min_length=10)
    published: bool = True

    def authorize(self, request, user) -> bool:
        return user is not None


class UpdatePostRequest(FormRequest):
    title: str | None = Field(default=None, min_length=3, max_length=150)
    body: str | None = Field(default=None, min_length=10)
    published: bool | None = None

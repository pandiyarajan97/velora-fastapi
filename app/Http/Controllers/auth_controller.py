from fastapi.responses import JSONResponse
from velora import Auth, Hash, ValidationException
from app.Http.Requests.requests import LoginRequest, RegisterRequest
from app.Models.user import User


class AuthController:
    async def register(self, request: RegisterRequest):
        if User.first_where(email=request.email) is not None:
            raise ValidationException({"email": ["The email has already been taken."]})
        user = User.create({
            "name": request.name,
            "email": request.email,
            "password": Hash.make(request.password),
            "role": "member",
        })
        token = Auth.issue_token(user, name="api-token")
        return JSONResponse({"user": user.to_dict(), "token": token}, status_code=201)

    async def login(self, request: LoginRequest):
        if not Auth.guard("api").attempt({"email": request.email, "password": request.password}):
            return JSONResponse({"message": "Invalid credentials."}, status_code=401)
        user = Auth.guard("api").user()
        token = Auth.issue_token(user, name="api-token")
        return {"user": user.to_dict(), "token": token}

    async def me(self, request):
        user = Auth.user()
        return {"user": user.to_dict() if user else None}

    async def logout(self, request):
        Auth.guard("api").revoke_current_token()
        return {"message": "Logged out."}

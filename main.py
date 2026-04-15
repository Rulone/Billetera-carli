from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, ForeignKey
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from passlib.context import CryptContext
from jose import JWTError, jwt
from datetime import datetime, timedelta
import os

# --- CONFIGURACIÓN DE SEGURIDAD ---
SECRET_KEY = "CARLI_PRO_SECRET_KEY_2026" # Cambiar en producción
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 # 1 día

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

# --- BASE DE DATOS ---
# Si usas Render o Railway, la URL vendrá de una variable de entorno
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./billetera_real.db")
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# --- MODELOS ---
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String)
    email = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    balance = Column(Float, default=0.0)

class Transaction(Base):
    __tablename__ = "transactions"
    id = Column(Integer, primary_key=True)
    sender_id = Column(Integer, ForeignKey("users.id"))
    receiver_id = Column(Integer, ForeignKey("users.id"))
    amount = Column(Float)
    fee = Column(Float)
    type = Column(String) # TRANSFER_OUT, CASH_IN
    timestamp = Column(DateTime, default=datetime.utcnow)

Base.metadata.create_all(bind=engine)
app = FastAPI(title="Billetera Marco Carli API")

# --- FUNCIONES DE APOYO ---
def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

# --- RUTAS ---

@app.post("/token")
async def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form_data.username).first()
    if not user or not pwd_context.verify(form_data.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Credenciales incorrectas")
    
    access_token = create_access_token(data={"sub": user.email})
    return {"access_token": access_token, "token_type": "bearer"}

@app.get("/balance")
async def get_balance(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    user = db.query(User).filter(User.email == payload.get("sub")).first()
    return {"balance": user.balance, "full_name": user.full_name}

@app.post("/transferir")
async def transferir(receptor_id: int, monto: float, token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    emisor = db.query(User).filter(User.email == payload.get("sub")).first()
    receptor = db.query(User).filter(User.id == receptor_id).first()
    admin = db.query(User).filter(User.id == 0).first() # Vos (Marco Carli)

    comision = monto * 0.01
    total = monto + comision

    if emisor.balance < total:
        raise HTTPException(status_code=400, detail="Saldo insuficiente")

    # Ejecutar movimiento
    emisor.balance -= total
    receptor.balance += monto
    admin.balance += comision

    # Registrar transacción
    tx = Transaction(sender_id=emisor.id, receiver_id=receptor.id, amount=monto, fee=comision, type="TRANSFER_OUT")
    db.add(tx)
    db.commit()
    
    return {"status": "success", "new_balance": emisor.balance}

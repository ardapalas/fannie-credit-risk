"""Servis saglayicilari (FastAPI Depends). Router'lar bunlari kullanir; boylece rest katmani
integration katmanini (oturum, repository) hic gormez: rest -> service -> integration."""
from fastapi import Depends, Request
from sqlalchemy.orm import Session

from api.integration.db.repository import (DagilimDeposu, EyaletDeposu, KusakDeposu, MakroDeposu,
                                           MetrikDeposu, SaglikDeposu, SenaryoDeposu, VintageDeposu)
from api.integration.db.session import oturum_al
from api.service.ask_service import AskService
from api.service.ask_tools import AskTools
from api.service.kredi_servisi import DegerlendirmeServisi
from api.service.servisler import (EyaletServisi, KusakServisi, MetrikServisi, SaglikServisi,
                                   SenaryoServisi, VintageServisi)


def vintage_servisi(o: Session = Depends(oturum_al)) -> VintageServisi:
    return VintageServisi(VintageDeposu(o))


def kusak_servisi(o: Session = Depends(oturum_al)) -> KusakServisi:
    return KusakServisi(KusakDeposu(o))


def eyalet_servisi(o: Session = Depends(oturum_al)) -> EyaletServisi:
    return EyaletServisi(EyaletDeposu(o))


def metrik_servisi(o: Session = Depends(oturum_al)) -> MetrikServisi:
    return MetrikServisi(MetrikDeposu(o))


def senaryo_servisi(o: Session = Depends(oturum_al)) -> SenaryoServisi:
    return SenaryoServisi(SenaryoDeposu(o))


def kredi_modeli(request: Request):
    """Uygulama acilisinda BIR KEZ yuklenen dondurulmus model (yoksa None). Testlerde sahte modelle degistirilir."""
    return getattr(request.app.state, "kredi_modeli", None)


def saglik_servisi(o: Session = Depends(oturum_al), model=Depends(kredi_modeli)) -> SaglikServisi:
    return SaglikServisi(SaglikDeposu(o), SenaryoDeposu(o), model_yuklendi=model is not None)


def degerlendirme_servisi(o: Session = Depends(oturum_al), model=Depends(kredi_modeli)) -> DegerlendirmeServisi:
    return DegerlendirmeServisi(model, MakroDeposu(o), DagilimDeposu(o))


def llm_client(request: Request):
    """Acilista BIR KEZ kurulan OpenAI istemcisi (anahtar yoksa None). Testlerde sahte istemciyle degistirilir."""
    return getattr(request.app.state, "llm_client", None)


def ask_service(o: Session = Depends(oturum_al), llm=Depends(llm_client)) -> AskService:
    tools = AskTools(KusakServisi(KusakDeposu(o)), EyaletServisi(EyaletDeposu(o)), VintageServisi(VintageDeposu(o)),
                     MetrikServisi(MetrikDeposu(o)), SenaryoServisi(SenaryoDeposu(o)), MakroDeposu(o))
    return AskService(llm, tools)

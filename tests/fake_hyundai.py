"""
Faux serveur mybluelink.ca, branché sous la bibliothèque hyundai_kia_connect_api.

Les formats sont ceux que la bibliothèque sait lire; ils n'ont pas été relevés
sur un vrai compte.
"""

import json
from types import SimpleNamespace

CAR_ID = "car-1"
VIN = "KM8TESTTESTTEST01"
CODE = "654321"
PIN = "1234"


def _ok(result=None, **headers):
    return {"responseHeader": {"responseCode": 0}, "result": result or {}}, headers


def _error(code, desc="refusé"):
    return {
        "responseHeader": {"responseCode": 1},
        "error": {"errorCode": code, "errorDesc": desc},
    }, {}


class FakeHyundai:
    def __init__(self):
        self.calls = []
        self.bodies = {}
        self.overrides = {}  # chemin -> réponse, ou exception à lever
        self.locked = True
        self.openings = {}
        self.schedule = None  # horaire de recharge réglé dans la voiture
        self.status_date = "20261230150000"
        self.odometer = 24310
        self.position = {"lat": 46.8, "lon": -71.2}

    def count(self, path):
        return self.calls.count(path)

    def post(self, url, data=None, json=None, headers=None, **_):  # noqa: A002
        path = url.split("/tods/api/")[1]
        body = json if json is not None else _loads(data)
        self.calls.append(path)
        self.bodies[path] = body
        if path in self.overrides:
            answer = self.overrides[path]
            if isinstance(answer, Exception):
                raise answer
        else:
            answer = self._answer(path, body)
        payload, response_headers = answer
        return SimpleNamespace(
            json=lambda: payload,
            headers=response_headers,
            text="",
            status_code=200,
            ok=True,
        )

    def _answer(self, path, body):
        token = {"accessToken": "acces", "refreshToken": "renouvellement", "expireIn": 86400}
        match path:
            case "v2/login":
                return _error("7110")
            case "mfa/selverifmeth":
                return _ok(
                    {"userInfoUuid": "u", "emailList": ["j@example.com"], "userPhone": "418"}
                )
            case "mfa/sendotp":
                return _ok({"otpKey": "cle"})
            case "mfa/validateotp":
                ok = body["otpNo"] == CODE
                return _ok({"verifiedOtp": ok, "otpValidationKey": "v"})
            case "mfa/genmfatkn":
                return _ok({"token": token})
            case "vhcllst":
                car = {
                    "vehicleId": CAR_ID,
                    "nickName": "Ioniq",
                    "modelName": "IONIQ 5",
                    "modelYear": "2024",
                    "vin": VIN,
                    "fuelKindCode": "E",
                    "dtcCount": 0,
                    "genType": "2",
                }
                return _ok({"vehicles": [car]})
            case "lstvhclsts" | "rltmvhclsts":
                return _ok({"status": self._status()})
            case "nxtsvc":
                return _ok(
                    {
                        "maintenanceInfo": {
                            "currentOdometer": self.odometer,
                            "currentOdometerUnit": 1,
                        }
                    }
                )
            case "fndmcr":
                return _ok({"coord": self.position, "time": self.status_date})
            case "evc/selsoc":
                levels = [{"plugType": 0, "level": 80}, {"plugType": 1, "level": 90}]
                return {"responseHeader": {"responseCode": 0}, "result": levels}, {}
            case "alerts/maintenance/evTripDetails":
                day = {
                    "startdate": "2026-12-29 00:00:00",
                    "totalused": 9600,
                    "drivetrain": 7100,
                    "climate": 1900,
                    "accessories": 600,
                    "batterycare": 0,
                    "regen": 2100,
                    "distance": 48,
                }
                return _ok({"tripdetails": [day, {**day, "distance": 0}]})
            case "vrfypin":
                return _ok({"pAuth": "p"}) if body["pin"] == PIN else _error("7312")
            case "drlck" | "drulck":
                self.locked = path == "drlck"
                return _ok(transactionId="tx-1")
            case "v2/rc/ev/getrescharge":
                return _ok(self.schedule)
            case "v2/rc/ev/reschargeset":
                return _ok(transactionId="tx-1")
            case "evc/rfon" | "evc/rfoff" | "evc/rcstrt" | "evc/rcstp" | "evc/setsoc":
                return _ok(transactionId="tx-1")
            case "rmtsts":
                return _ok({"transaction": {"apiStatusCode": "200", "apiResult": "C"}})
        return _ok()

    def _status(self):
        return {
            "lastStatusDate": self.status_date,
            "doorLock": self.locked,
            "airCtrlOn": False,
            **self.openings,
            "battery": {"batSoc": 88},
            "evStatus": {
                "batteryStatus": 72,
                "batteryCharge": True,
                "batteryPlugin": 2,
                "remainTime2": {"atc": {"value": 95, "unit": 1}},
                "drvDistance": [{"rangeByFuel": {"evModeRange": {"value": 318, "unit": 1}}}],
            },
        }


def _loads(data):
    return json.loads(data) if data else {}

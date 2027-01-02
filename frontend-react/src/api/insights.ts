import type {
  Agenda,
  Arrival,
  ChargeAlert,
  Battery12V,
  BatteryHealth,
  ChargeHistory,
  ConsumptionHistory,
  EcoHistory,
  HomeAssistantLink,
  JournalEvent,
  EntryWrite,
  MaintenanceItemWrite,
  MaintenanceOverview,
  MonthlyReport,
  Parking,
  ImportChoice,
  ImportReport,
  PublicCharge,
  PublicChargeWrite,
  ReadingPace,
  Recall,
  RecallOverview,
  ResaleChoice,
  StandbyHistory,
  StormPlan,
  TireSetWrite,
  Tomorrow,
  Trip,
  TripEstimate,
  VehicleConfig,
  Wash,
  ZoneState,
} from "../types";
import { localToday } from "../format";
import { client, downloadFrom } from "./client";

const vehicle = (id: number) => `/vehicles/${id}`;

export const getCharges = async (id: number, days: number) =>
  (await client.get<ChargeHistory>(`${vehicle(id)}/history/charges`, { params: { days } }))
    .data;

export const getConsumption = async (id: number, days: number) =>
  (
    await client.get<ConsumptionHistory>(`${vehicle(id)}/history/consumption`, {
      params: { days },
    })
  ).data;

export const getStandby = async (id: number) =>
  (await client.get<StandbyHistory>(`${vehicle(id)}/history/standby`)).data;

export const getEco = async (id: number) =>
  (await client.get<EcoHistory>(`${vehicle(id)}/history/eco`)).data;

export const getBattery = async (id: number) =>
  (await client.get<BatteryHealth>(`${vehicle(id)}/history/battery`)).data;

export const getBattery12V = async (id: number) =>
  (await client.get<Battery12V>(`${vehicle(id)}/history/battery-12v`)).data;

/** Chaque écriture retourne l'état complet, recalculé par le serveur. */
const upkeep = (id: number, path = "") => `${vehicle(id)}/maintenance${path}`;
const post = async (url: string, body: unknown) =>
  (await client.post<MaintenanceOverview>(url, body)).data;
const put = async (url: string, body: unknown) =>
  (await client.put<MaintenanceOverview>(url, body)).data;
const remove = async (url: string) => (await client.delete<MaintenanceOverview>(url)).data;

export const getMaintenance = async (id: number) =>
  (await client.get<MaintenanceOverview>(upkeep(id))).data;
export const addMaintenanceItem = (id: number, item: MaintenanceItemWrite) =>
  post(upkeep(id, "/items"), item);
export const changeMaintenanceItem = (
  id: number,
  itemId: number,
  item: MaintenanceItemWrite,
) => put(upkeep(id, `/items/${itemId}`), item);
export const deleteMaintenanceItem = (id: number, itemId: number) =>
  remove(upkeep(id, `/items/${itemId}`));
export const addTires = (id: number, tires: TireSetWrite) => post(upkeep(id, "/tires"), tires);
export const changeTires = (id: number, tiresId: number, tires: TireSetWrite) =>
  put(upkeep(id, `/tires/${tiresId}`), tires);
export const deleteTires = (id: number, tiresId: number) =>
  remove(upkeep(id, `/tires/${tiresId}`));
export const addEntry = (id: number, entry: EntryWrite) => post(upkeep(id, "/log"), entry);
export const changeEntry = (id: number, entryId: number, entry: EntryWrite) =>
  put(upkeep(id, `/log/${entryId}`), entry);
export const deleteEntry = (id: number, entryId: number) =>
  remove(upkeep(id, `/log/${entryId}`));
const entryReceipt = (id: number, entryId: number) => upkeep(id, `/log/${entryId}/receipt`);
export const sendEntryReceipt = async (id: number, entryId: number, receipt: Blob) =>
  (
    await client.put<MaintenanceOverview>(entryReceipt(id, entryId), receipt, {
      headers: { "Content-Type": receipt.type },
    })
  ).data;
export const getEntryReceipt = async (id: number, entryId: number) =>
  (await client.get<Blob>(entryReceipt(id, entryId), { responseType: "blob" })).data;
export const deleteEntryReceipt = (id: number, entryId: number) =>
  remove(entryReceipt(id, entryId));
export const exportLog = (id: number) =>
  downloadFrom(client, upkeep(id, "/export"), "entretien.csv");

export const getRecalls = async (id: number) =>
  (await client.get<RecallOverview>(`${vehicle(id)}/recalls`)).data;

export const checkRecalls = async (id: number) =>
  (
    await client.post<RecallOverview>(`${vehicle(id)}/recalls/check`, null, {
      timeout: 90_000,
    })
  ).data;

export const confirmVinCheck = async (id: number) =>
  (await client.post<RecallOverview>(`${vehicle(id)}/recalls/vin-check`)).data;

export const answerRecall = async (
  id: number,
  number: string,
  answer: Recall["answer"],
  repairedOn?: string,
) =>
  (
    await client.put<RecallOverview>(`${vehicle(id)}/recalls/${number}`, {
      answer,
      repaired_on: repairedOn ?? null,
    })
  ).data;

export const getReports = async (id: number) =>
  (await client.get<MonthlyReport[]>(`${vehicle(id)}/reports`)).data;

export const getTrips = async (id: number, days: number) =>
  (await client.get<Trip[]>(`${vehicle(id)}/trips`, { params: { days } })).data;

export const deleteTrip = (id: number, tripId: number) =>
  client.delete(`${vehicle(id)}/trips/${tripId}`);

export const deleteAllTrips = (id: number) => client.delete(`${vehicle(id)}/trips`);

export const exportTrips = (id: number) =>
  downloadFrom(client, `${vehicle(id)}/trips/export`, "trajets.csv");

export const getTripEstimate = async (id: number, distanceKm: number) =>
  (
    await client.get<TripEstimate>(`${vehicle(id)}/trip-estimate`, {
      params: { distance_km: distanceKm },
    })
  ).data;

export const getStormPlan = async (id: number) =>
  (await client.get<StormPlan | null>(`${vehicle(id)}/storm`)).data;

export const getHomeAssistant = async () =>
  (await client.get<HomeAssistantLink>("/home-assistant")).data;

export const getReadingPace = async (id: number) =>
  (await client.get<ReadingPace>(`${vehicle(id)}/pace`)).data;

export const getZoneState = async (id: number) =>
  (await client.get<ZoneState>(`${vehicle(id)}/zones`)).data;

export const getChargeAlert = async (id: number) =>
  (await client.get<ChargeAlert | null>(`${vehicle(id)}/charge-alert`)).data;

export const getEvents = async (id: number) =>
  (await client.get<JournalEvent[]>(`${vehicle(id)}/events`)).data;

export const getSettings = async (id: number) =>
  (await client.get<VehicleConfig>(`${vehicle(id)}/settings`)).data;

export const saveSettings = async (id: number, config: VehicleConfig) =>
  (await client.put<VehicleConfig>(`${vehicle(id)}/settings`, config)).data;

export const setHomeHere = async (id: number) =>
  (await client.post<VehicleConfig>(`${vehicle(id)}/settings/home`)).data;

export const getPushKey = async () =>
  (await client.get<{ key: string }>("/push/key")).data.key;

export const addPushSubscription = (subscription: PushSubscriptionJSON) =>
  client.post("/push/subscriptions", {
    endpoint: subscription.endpoint,
    keys: subscription.keys,
  });

export const removePushSubscription = (endpoint: string) =>
  client.post("/push/subscriptions/remove", { endpoint });

export const sendTestAlert = async () =>
  (await client.post<{ sent: number }>("/push/test")).data.sent;

/** Nulle : aucune place notée. */
export const getParking = async (id: number) =>
  (await client.get<Parking | null>(`${vehicle(id)}/parking`)).data;

/** Sans position du téléphone, le serveur s'en remet à celle de la voiture. */
export const noteParking = async (id: number, place: GeolocationCoordinates | null) =>
  (
    await client.put<Parking>(`${vehicle(id)}/parking`, {
      latitude: place?.latitude,
      longitude: place?.longitude,
      accuracy_m: place?.accuracy,
    })
  ).data;

export const forgetParking = (id: number) => client.delete(`${vehicle(id)}/parking`);

export const writeParkingNote = async (id: number, note: string) =>
  (await client.put<Parking>(`${vehicle(id)}/parking/note`, { note })).data;

export const setParkingReminder = async (
  id: number,
  reminder: { minutes?: number; until?: string; lead_minutes: number },
) => (await client.put<Parking>(`${vehicle(id)}/parking/reminder`, reminder)).data;

export const extendParkingReminder = async (id: number, minutes: number) =>
  (await client.post<Parking>(`${vehicle(id)}/parking/reminder/extend`, { minutes })).data;

export const cancelParkingReminder = async (id: number) =>
  (await client.delete<Parking>(`${vehicle(id)}/parking/reminder`)).data;

/** destination : null = le choix enregistré, "" = comme d'habitude */
export const getTomorrow = async (id: number, destination: string | null) =>
  (
    await client.get<Tomorrow>(`${vehicle(id)}/tomorrow`, {
      params: destination === null ? {} : { destination },
    })
  ).data;

export const getArrival = async (
  id: number,
  params: {
    distance_km: number;
    duration_minutes: number;
    leave_in: number;
    place?: string;
    battery: boolean;
  },
) => (await client.get<Arrival>(`${vehicle(id)}/arrival`, { params })).data;

export const getAgenda = async (id: number, refresh = false) =>
  (await client.get<Agenda>(`${vehicle(id)}/agenda`, { params: { refresh } })).data;

export const getWash = async (id: number) =>
  (await client.get<Wash | null>(`${vehicle(id)}/wash`)).data;

/** Commence, ou vérifie de nouveau. Le verdict attend ensuite un nouveau relevé. */
export const checkWash = async (id: number) =>
  (await client.put<Wash>(`${vehicle(id)}/wash`)).data;

export const finishWash = async (id: number) =>
  (await client.post<Wash>(`${vehicle(id)}/wash/finish`)).data;

export const forgetWash = (id: number) => client.delete(`${vehicle(id)}/wash`);

/** Le nom du fichier ne dit rien de la voiture, sauf la date du dossier. */
export const downloadResale = (id: number, choice: ResaleChoice) =>
  downloadFrom(client, `${vehicle(id)}/resale`, `dossier-de-revente-${localToday()}.pdf`, {
    params: choice,
    // « section=a&section=b », comme le serveur l'attend
    paramsSerializer: { indexes: null },
    timeout: 120_000,
  });

const payments = (id: number, path = "") => `${vehicle(id)}/public-charges${path}`;

export const addPublicCharge = async (id: number, charge: PublicChargeWrite) =>
  (await client.post<PublicCharge>(payments(id), charge)).data;

export const changePublicCharge = async (
  id: number,
  chargeId: number,
  charge: PublicChargeWrite,
) => (await client.put<PublicCharge>(payments(id, `/${chargeId}`), charge)).data;

export const deletePublicCharge = (id: number, chargeId: number) =>
  client.delete(payments(id, `/${chargeId}`));

/** Montre ce que le fichier contient. N'ajoute rien sans `save`. */
export const importCharges = async (id: number, file: File, choice: ImportChoice) =>
  (
    await client.post<ImportReport>(payments(id, "/import"), file, {
      params: choice,
      headers: { "Content-Type": "text/csv" },
    })
  ).data;

export const undoImport = (id: number, batch: number) =>
  client.delete(payments(id, `/import/${batch}`));

export const sendReceipt = (id: number, chargeId: number, receipt: Blob) =>
  client.put(payments(id, `/${chargeId}/receipt`), receipt, {
    headers: { "Content-Type": receipt.type },
  });

export const getReceipt = async (id: number, chargeId: number) =>
  (await client.get<Blob>(payments(id, `/${chargeId}/receipt`), { responseType: "blob" }))
    .data;

export const deleteReceipt = (id: number, chargeId: number) =>
  client.delete(payments(id, `/${chargeId}/receipt`));

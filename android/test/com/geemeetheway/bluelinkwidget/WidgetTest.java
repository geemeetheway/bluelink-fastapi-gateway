package com.geemeetheway.bluelinkwidget;

import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.util.Objects;
import java.util.TimeZone;

/** Vérifications sans téléphone : java -ea, lancé par build.sh. */
final class WidgetTest {
    private static final TimeZone TORONTO = TimeZone.getTimeZone("America/Toronto");
    private static final String FULL =
            "{\"name\":\"Ioniq\",\"battery_level\":72,\"range_km\":318.4,\"doors_locked\":true,"
                    + "\"is_charging\":false,\"read_at\":\"2026-12-31T13:12:00.123456Z\"}";
    private static final long HOUR = 3_600_000L;

    public static void main(String[] args) throws Exception {
        reading();
        time();
        addresses();
        server();
        apps();
        System.out.println("Tests du widget : tout passe");
    }

    private static void reading() throws Exception {
        Reading full = Reading.parse(FULL);
        same("72\u00a0%", full.levelText());
        same("318\u00a0km", full.rangeText());
        same("Verrouillées", full.doorsText());
        same("Relevé à 8\u00a0h\u00a012", full.readText(full.readAt + HOUR, TORONTO));

        Reading open = Reading.parse(FULL.replace("true", "false"));
        same("Déverrouillées", open.doorsText());
        same("318\u00a0km en recharge",
                Reading.parse(FULL.replace("\"is_charging\":false", "\"is_charging\":true"))
                        .rangeText());

        Reading unknown =
                Reading.parse(
                        "{\"battery_level\":null,\"range_km\":null,\"doors_locked\":null,"
                                + "\"is_charging\":null,\"read_at\":\"2026-12-31T13:12:00Z\"}");
        same("—", unknown.levelText());
        same("", unknown.rangeText());
        same("Portes : inconnu", unknown.doorsText());
    }

    private static void apps() {
        same("com.addenergie.circuitelectrique", Apps.packageFor("circuit-electrique"));
        same("com.teslamotors.tesla", Apps.packageFor("tesla"));
        same(null, Apps.packageFor("com.android.settings"));
        same(null, Apps.packageFor(""));
        same(null, Apps.packageFor(null));
    }

    private static void time() throws Exception {
        long at = Reading.parse(FULL).readAt;
        same("à 8\u00a0h\u00a012", Reading.when(at, at + 15 * HOUR, TORONTO));
        same("hier à 8\u00a0h\u00a012", Reading.when(at, at + 16 * HOUR, TORONTO));
        same("le 31 décembre à 8\u00a0h\u00a012", Reading.when(at, at + 72 * HOUR, TORONTO));
    }

    private static void addresses() throws Exception {
        same("https://pc.exemple.ts.net", Server.cleanUrl(" https://pc.exemple.ts.net/#admin "));
        same("https://pc.exemple.ts.net", Server.cleanUrl("pc.exemple.ts.net"));
        same("https://pc.exemple.ts.net:8443", Server.cleanUrl("https://pc.exemple.ts.net:8443/"));
        for (String bad : new String[] {"http://pc", "https://", "https://a@b.com", "x y", ""}) {
            try {
                Server.cleanUrl(bad);
            } catch (Server.Problem expected) {
                continue;
            }
            throw new AssertionError("Adresse acceptée : " + bad);
        }
    }

    private static void server() throws Exception {
        final int[] status = {200};
        final String[] body = {FULL};
        final String[] seen = {null};
        HttpServer http = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        http.createContext(
                "/api/v1/widget",
                exchange -> {
                    seen[0] = exchange.getRequestHeaders().getFirst("X-API-Key");
                    byte[] bytes = body[0].getBytes("UTF-8");
                    exchange.getResponseHeaders().set("Location", "http://127.0.0.1:1/");
                    exchange.sendResponseHeaders(status[0], bytes.length);
                    exchange.getResponseBody().write(bytes);
                    exchange.close();
                });
        http.start();
        String base = "http://127.0.0.1:" + http.getAddress().getPort();
        same(FULL, Server.fetch(base, "cle"));
        same("cle", seen[0]);
        problem("Clé refusée par le serveur", status, 401, base);
        problem("Aucun relevé sur le serveur", status, 404, base);
        problem("Erreur 503 du serveur", status, 503, base);
        problem("Erreur 302 du serveur", status, 302, base);
        body[0] = "<html>";
        problem("Réponse inattendue du serveur", status, 200, base);
        http.stop(0);
        problem("Serveur injoignable", status, 200, base);
    }

    private static void problem(String expected, int[] status, int code, String base) {
        status[0] = code;
        try {
            Server.fetch(base, "cle");
        } catch (Server.Problem problem) {
            same(expected, problem.getMessage());
            return;
        }
        throw new AssertionError("Aucune erreur pour " + code);
    }

    private static void same(Object expected, Object actual) {
        if (!Objects.equals(expected, actual)) {
            throw new AssertionError("Attendu : " + expected + ", obtenu : " + actual);
        }
    }
}

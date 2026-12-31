package com.geemeetheway.bluelinkwidget;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import org.json.JSONException;

/** Appel au serveur. Sans code Android : testé sur un ordinateur. */
final class Server {
    /** Le message est destiné à l'écran. */
    static final class Problem extends Exception {
        Problem(String message) {
            super(message);
        }
    }

    private static final int TIMEOUT_MS = 15_000;
    private static final int MAX_BYTES = 10_000;

    private Server() {}

    /** Garde l'origine seulement : on peut coller l'adresse complète de la page. */
    static String cleanUrl(String text) throws Problem {
        String trimmed = text.trim();
        if (!trimmed.contains("://")) trimmed = "https://" + trimmed;
        try {
            URI uri = new URI(trimmed);
            boolean https = "https".equalsIgnoreCase(uri.getScheme());
            if (https && uri.getHost() != null && uri.getUserInfo() == null) {
                String port = uri.getPort() == -1 ? "" : ":" + uri.getPort();
                return "https://" + uri.getHost() + port;
            }
        } catch (java.net.URISyntaxException e) {
            // Même message qu'une adresse sans https
        }
        throw new Problem("L'adresse doit commencer par https://");
    }

    /** Retourne la réponse JSON, déjà vérifiée. Ne réveille pas la voiture. */
    static String fetch(String baseUrl, String key) throws Problem {
        HttpURLConnection connection = null;
        try {
            connection = (HttpURLConnection) new URL(baseUrl + "/api/v1/widget").openConnection();
            connection.setConnectTimeout(TIMEOUT_MS);
            connection.setReadTimeout(TIMEOUT_MS);
            // Une redirection enverrait la clé ailleurs.
            connection.setInstanceFollowRedirects(false);
            connection.setRequestProperty("X-API-Key", key);
            int status = connection.getResponseCode();
            if (status == 401) throw new Problem("Clé refusée par le serveur");
            if (status == 404) throw new Problem("Aucun relevé sur le serveur");
            if (status != 200) throw new Problem("Erreur " + status + " du serveur");
            String body = read(connection.getInputStream());
            Reading.parse(body);
            return body;
        } catch (IOException e) {
            throw new Problem("Serveur injoignable");
        } catch (JSONException e) {
            throw new Problem("Réponse inattendue du serveur");
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    private static String read(InputStream input) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buffer = new byte[1024];
        int count;
        while ((count = input.read(buffer)) != -1 && out.size() < MAX_BYTES) {
            out.write(buffer, 0, count);
        }
        return out.toString("UTF-8");
    }
}

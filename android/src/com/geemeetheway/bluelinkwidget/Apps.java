package com.geemeetheway.bluelinkwidget;

/**
 * Les seules applications que la page peut faire ouvrir. Sans code Android : testé sur un
 * ordinateur.
 */
final class Apps {
    private Apps() {}

    /** Nul si le nom n'est pas dans la liste : une page Web peut demander n'importe quoi. */
    static String packageFor(String name) {
        if ("circuit-electrique".equals(name)) return "com.addenergie.circuitelectrique";
        if ("tesla".equals(name)) return "com.teslamotors.tesla";
        return null;
    }
}

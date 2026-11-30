PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS clientes (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 nombre TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
 direccion TEXT NOT NULL, password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS comics (
 id INTEGER PRIMARY KEY, titulo TEXT NOT NULL, descripcion TEXT NOT NULL,
 precio_centavos INTEGER NOT NULL CHECK(precio_centavos >= 0)
);
CREATE TABLE IF NOT EXISTS compras (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 cliente_id INTEGER NOT NULL REFERENCES clientes(id),
 comic_id INTEGER NOT NULL REFERENCES comics(id),
 cantidad INTEGER NOT NULL CHECK(cantidad BETWEEN 1 AND 10),
 precio_centavos INTEGER NOT NULL CHECK(precio_centavos >= 0),
 fecha TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
INSERT OR IGNORE INTO comics VALUES
 (1,'Batman: Año Uno','El comienzo de un héroe.',15000),
 (2,'Spider-Man: Entre las sombras','Una aventura del arácnido.',12000),
 (3,'Superman: El último hijo','Una historia de esperanza.',14000),
 (4,'X-Men: Días del futuro pasado','Un futuro en peligro.',16000),
 (5,'Mujer Maravilla: Orígenes','El viaje de una guerrera.',13000);

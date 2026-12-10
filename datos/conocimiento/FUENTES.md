# Fuentes y alcance de la revisión

Compilación elaborada el 4 de diciembre de 2026. Texto original de síntesis educativa, no copia literal de fichas. El catálogo aportado por el usuario fija los IDs, nombres internos y etiquetas de presencia. Las fuentes ornitológicas externas amplían y, cuando corresponde, aclaran taxonomía y migración. Las observaciones locales no fueron verificadas con series de censos. Las categorías de conservación pueden actualizarse.

## Fuentes de consulta

- Catálogo local de ObreVision Voice: `datos/catalogo/fichas.json` y `datos/alias_especies.json`, ZIP aportado por el usuario.
- ROC, catálogo Aves de Chile y Atlas de las Aves Nidificantes de Chile: https://www.redobservadores.cl/ (referencia general para identificación, reproducción y distribución).
- ROC, cisne de cuello negro: https://www.redobservadores.cl/aves/cisne-de-cuello-negro/
- ROC, pato jergón grande: https://www.redobservadores.cl/aves/pato-jergon-grande/
- ROC, tagua común: https://www.redobservadores.cl/aves/tagua-comun/
- Guardián de la Fauna, pato rana de pico ancho: https://guardiandelafauna.cl/especies/pato-rana-de-pico-ancho
- ROC, pato cuchara: https://www.redobservadores.cl/aves/pato-cuchara/
- ROC, pato anteojillo: https://www.redobservadores.cl/aves/pato-anteojillo/
- ROC, huala: https://www.redobservadores.cl/aves/huala/
- ROC, blanquillo: https://www.redobservadores.cl/aves/blanquillo/
- ROC, playero de Baird: https://www.redobservadores.cl/aves/playero-de-baird/
- SIMBIO, becacina: https://simbio.mma.gob.cl/Especies/Details/4887
- Aves Nativas Chilenas, garza grande: https://avesnativaschilenas.cl/especie/garza-grande/
- Museo de Historia Natural de Concepción, aves nativas (huairavo, yeco): https://www.mhnconcepcion.gob.cl/galeria/aves-nativas
- ROC, lechuza: https://www.redobservadores.cl/aves/lechuza/
- SIMBIO, hued-hued del sur: https://simbio.mma.gob.cl/Especies/Details/5014
- Fundación Conservación Marina, flamenco chileno: https://fcmarina.cl/programas/flamenco-chileno
- ROC, Día de la Gaviota: https://www.redobservadores.cl/proyectos/dia-de-la-gaviota/
- ROC, 16.º proceso RCE (gaviota de Franklin): https://www.redobservadores.cl/resultados-decimo-sexto-proceso-de-clasificacion-de-especies/
- SIMBIO, yeco: https://simbio.mma.gob.cl/Especies/Details/19369
- Museo de Historia Natural de Valparaíso, migración: https://www.mhnv.gob.cl/noticias/aves-migratorias-embajadoras-de-la-biodiversidad
- MMA, monitoreo de avifauna de Cáhuil y migración: https://mma.gob.cl/censos-de-aves-realizados-por-proyecto-gef-humedales-costeros-suman-30-nuevos-registros-de-especies-en-laguna-de-cahuil/
- SERNATUR, aves migratorias: https://chile.travel/blog/birdwatching-en-chile-descubre-algunas-de-nuestras-aves-chilenas/
- Boletín MNHN, registro del chorlo picogrueso: https://boletinmnhn.cl/index.php/ojs/article/view/237
- Chile Patrimonios, Boletín 59, aves de Rapa Nui: https://www.chilepatrimonios.gob.cl/ficha?doi=11HNM-64583&seccion=recursos
- Angostura del Biobío, zona de avistamiento: https://angosturadelbiobio.cl/?p=6070
- Colbún, biodiversidad y conservación: https://colbun.cl/corporativo/medio-ambiente/biodiversidad-y-conservacion

## Notas taxonómicas para revisar en MySQL

- ID 13: Tyto alba en el catálogo, Tyto furcata en ROC y SIMBIO para la lechuza americana. No se cambió ningún ID.
- ID 4: Oxyura ferruginea es pato rana de pico ancho, no Oxyura vittata (pico delgado).
- ID 8: blanquillo austral Podiceps occipitalis; algunas listas separan poblaciones altoandinas (juninensis).
- ID 17: Nannopterum brasilianum, antes Phalacrocorax brasilianus.
- ID 5: Spatula platalea, antes Anas platalea.
- ID 6: Speculanas specularis, antes Anas specularis.
- ID 10: Gallinago magellanica, históricamente parte de Gallinago paraguaiae.

Las fichas son complementarias, no una actualización SQL. Algunos rasgos biológicos generales son síntesis educativas y no se verificó cada frase contra una monografía especializada. No se ha validado el contenido por un ornitólogo ni se ha medido la frecuencia local.

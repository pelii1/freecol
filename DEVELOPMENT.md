# FreeCol – helyi fejlesztés az R1 munkafán

## Tiszta indítás

A parancsok az R1 forrásfájának gyökeréből, Bash alatt futnak. A tiszta R0 referenciacommit még nem tartalmaz Maven Wrappert: megismétléshez az R1 változtatásait is tartalmazó forrásmásolat kell. Meglévő munkafán először `git status --short --branch`; a Maven `clean` a buildkimenetet törli, a Git-munkafát nem állítja vissza. Ha fontos helyi buildkimeneted van, új forrásmásolaton dolgozz. A `data/`, `schema/`, `jars/`, `test/` és a wrapperfájlok is legyenek a másolatban.

Válassz teljes JDK 25-öt (ne csak JRE-t). Az alábbi útvonal példa; add meg a gépeden ténylegesen létező JDK-gyökeret. A POM a Maven JVM-nél és a fordítási toolchainnél is a 25-ös főverziót kéri. Ha Maven nem talál megfelelő toolchaint, ellenőrizd a helyi JDK-felismerést vagy a saját `~/.m2/toolchains.xml` beállítását; gépspecifikus útvonalat ne írj a POM-ba.

```bash
export JAVA_HOME=/usr/lib/jvm/java-25-openjdk
export PATH="$JAVA_HOME/bin:$PATH"
# Headless Linux build/teszt: ne nyisson a JVM valódi ALSA-eszközt.
export ALSA_CONFIG_PATH=/dev/null
java -version
javac -version
./mvnw --version
```

A Wrapper Maven 3.9.16-ot használ. Első indításnál szükség lehet hálózatra a Wrapperhez, a Maven pluginekhez és a publikus függőségekhez. A négy eredeti vendor JAR a `jars/` könyvtárban van; egyszer telepítsd őket az ehhez a projekthez választott helyi Maven-tárba. A CI ugyanezt a Bash-szkriptet használja: GNU `sha256sum`-mal ellenőrzi a lenyomatokat, és eltérésnél leáll. A `FREECOL_M2` legyen abszolút útvonal; már előkészített tárnál ezt állítsd be és lépj a buildhez. A parancs nem publikál semmit.

```bash
export FREECOL_M2="${FREECOL_M2:-$HOME/.cache/freecol-r1/m2}"
bash build-support/bootstrap-vendor.sh
```

Hiba esetén ne folytasd a következő szakasszal.

## Build, teszt és indítás

```bash
# Alapellenőrzés és csomagolás, profil nélkül
./mvnw -B -ntp -Dmaven.repo.local="$FREECOL_M2" clean verify

# Példa célzott tesztre; ez nem váltja ki az AllTests futását
./mvnw -B -ntp -Dmaven.repo.local="$FREECOL_M2" -Dtest=SaveLoadTest test

# Lefedettség: külön futás, a clean előtt mentsd el az előző riportot
./mvnw -B -ntp -Dmaven.repo.local="$FREECOL_M2" -Pcoverage clean verify
```

A teljes ellenőrzés a `net.sf.freecol.AllTests` suite-ot futtatja: az R1 referencia 439 sikeres teszt, nulla hiba és kihagyás. A tesztjelentés a `target/surefire-reports/`, a lefedettség a `target/site/jacoco/` alatt található. Az AllTests nem jelent minden tesztforrás automatikus futtatását. A tesztek headless módban futnak, de helyi socketet igényelnek. Hiányos gyorsítótár vagy tiltott socket esetén ne jelents sikeres ellenőrzést. A minőségkapu külön indítható: [quality/README.md](quality/README.md).

A csomagolt játék próbája külön, a `target/freecol/` könyvtárból fut. Tartsd együtt a JAR-t, a `jars/`, a `data/` és a `schema/` könyvtárat.

```bash
(cd target/freecol && java -jar FreeCol.jar --version)
# Grafikus indítás csak grafikus munkamenetben, a headless hangbeállítás nélkül:
(cd target/freecol && unset ALSA_CONFIG_PATH && java -jar FreeCol.jar)
```

## Offline build és reprodukálható JAR-ok (M1.10)

Az offline próbához azonos Maven-beállításokkal és azonos helyi tárral előbb futtasd le a fenti teljes `clean verify` parancsot hálózattal. Így a Wrapper disztribúciója és a teljes buildhez, tesztekhez és csomagoláshoz szükséges Maven-állományok is a gyorsítótárba kerülnek. Ha külön `MAVEN_USER_HOME` könyvtárat használsz a Wrapperhez, az offline próbán is ugyanazt add meg. A `-o` a Mavenre vonatkozik; a Wrapper első letöltését nem tiltja. A 439-es tesztcsomagnak offline módban is kell a helyi loopback.

Két külön, `target/` nélküli, azonos R1-forrásmásolatban futtasd, azonos JDK-val és előkészített gyorsítótárral:

```bash
./mvnw -o -B -ntp -Dmaven.repo.local="$FREECOL_M2" clean verify
(cd target/freecol && sha256sum FreeCol.jar FreeCol-metaserver.jar)
```

A két SHA-256 lenyomatot JAR-onként hasonlítsd össze. A POM rögzített UTC archívum-időbélyeget használ, nem az aktuális buildidőt. Ez az ellenőrzés azonos bemenetekre és környezetre vonatkozik. A külön profilok offline futtatásához előbb az adott profilt is futtasd le hálózattal.

## Opcionális diagnosztikai indítás (M1.09)

A [bin/freecol-diagnostic.sh](bin/freecol-diagnostic.sh) Bash-indító a csomagolt játék meglévő JUL naplózását használja. A szokásos indítás változatlan. Bash és GNU coreutils szükséges; JDK 25 ajánlott az R1 csomaghoz. Példa a forrásfa gyökeréből:

```bash
bash bin/freecol-diagnostic.sh --jar target/freecol/FreeCol.jar \
  --java "$JAVA_HOME/bin/java" --level FINE -- --no-intro
# Grafikus munkamenet nélkül, normál 0 kilépési kódú indulási próba:
bash bin/freecol-diagnostic.sh --jar target/freecol/FreeCol.jar \
  --java "$JAVA_HOME/bin/java" -- --version
```

A `--java` alapértéke a `JAVA_HOME/bin/java`, ennek hiányában a PATH-on található `java`. Ugyanaz a feloldott végrehajtható fájl adja a `-version` kimenetét és indítja a játékot. A launcher mindkét hívásnál kikapcsolja a `JAVA_TOOL_OPTIONS`, `JDK_JAVA_OPTIONS` és `_JAVA_OPTIONS` környezeti injektálást; ezek nem szolgálnak JVM-hangolásra ebben az indításban. A `--level` alapértéke `INFO`; megengedett értékek: `OFF`, `SEVERE`, `WARNING`, `INFO`, `CONFIG`, `FINE`, `FINER`, `FINEST`, `ALL`.

A `--` utáni paraméterek a FreeColhoz kerülnek. A natív `--log-file` és `--log-level` opciókat az indító kezeli; elutasítja egy kötőjeles, `=érték` alakú és rövidített változataikat is, beleértve a puszta `-l`/`--log` alakot és a teljes névhez `=` nélkül tapadó értékeket (`-log-file/útvonal`, `-log-levelOFF`). Konzervatívan értékpozícióban is elutasítja az ilyen tokeneket. Ez megakadályozza a futás naplójának átirányítását és a részletesség rejtett felülírását. Az indító a JAR könyvtárába lép, ezért a FreeColnak adott relatív fájlútvonalak onnan értendők; használj abszolút útvonalakat, ha ez nem kívánatos. A csomagot futás közben ne építsd újra és ne cseréld le.

Minden indítás új, `mktemp` által létrehozott 0700 jogosultságú könyvtárat kap; a létrehozott fájlokhoz 077 umask tartozik. A gyökér alapértéke `${XDG_STATE_HOME:-$HOME/.local/state}/freecol/diagnostics`, felülírható a `--run-root DIR` opcióval. A relatív gyökér a hívó munkakönyvtárából értendő, a `CDPATH` nem befolyásolja. Megbízható, saját tulajdonú helyet válassz. A futásazonosítót és a könyvtárat az indító a terminálra írja. A könyvtár tartalma:

- `report.txt`: futásazonosító, UTC kezdés, állapot, a tényleges JAR SHA-256 lenyomata mint buildazonosító, JUL-szint, alkalmazás- és launcher-kilépési állapot, a natív napló jelenléte. A lenyomat nem azonosítja külön a külső függőségeket vagy az adatfájlokat.
- `jvm-version.txt`: a kiválasztott Java `-version` kimenete.
- `output.log`: az előkészítés és a játék összevont stdout/stderr kimenete; futás közben például `tail -f` paranccsal követhető.
- `freecol.log`: a FreeCol saját JUL-naplója, ha a program eljutott a naplózás inicializálásáig. A `--version`, hibás kapcsoló vagy korai indulási hiba esetén hiányozhat; az indító nem gyárt helyette üres naplót.

Normál befejezéskor és az alkalmazás nem nulla kilépésekor `state=finished` készül, a launcher ugyanazzal a kóddal tér vissza. Ez a folyamat kilépési kódja, nem annak bizonyítéka, hogy minden háttérszál vagy játékművelet hibamentes volt. Előkészítési hiba esetén `state=preflight_failed`, az alkalmazás állapota `not_started`; a korábbi kimenet megmarad. Ha még a futáskönyvtár sem hozható létre, csak terminálhiba áll rendelkezésre. Futás közben a jelentés `state=running`, a launcher státusza `pending`. A játék futása alatt a launcher a TERM, INT és HUP jelet továbbítja a közvetlen gyermeknek, majd megvárja és learatja azt. A launcher státusza ilyenkor 128 + a legutóbbi jel száma; az alkalmazás státusza a tényleges várakozási eredmény (szabályos jelkezelő esetén akár 0). A csak launchernek küldött és a teljes folyamatcsoportnak küldött jel is támogatott; csoportjel esetén a gyermek a továbbított jelet is megkaphatja. GNU `env --default-signal` szükséges, hogy az aszinkron Bash-indítás ne hagyja figyelmen kívül az INT jelet a JVM-ben. A stdin öröklődik; a launchert előtérben indítsd, ha terminálbemenet kell. Már a hívótól ignorált INT jelet a Bash launcher nem tudja elkapni: ilyen háttérindításnál TERM-et használj.

A továbbítás a közvetlen játékfolyamatra vonatkozik, nem tetszőleges leszármazottakra vagy az előkészítés parancsaira. Nincs időkorlát vagy automatikus KILL: a jelet ignoráló gyermekre tovább vár. KILL, áramkimaradás vagy előkészítés alatti megszakítás után hiányos jelentés és életben maradó gyermek lehetséges. A végső jelentés írási vagy átnevezési hibája az eredeti stderr-re figyelmeztetést ír, és nem írja felül a kilépési kódot; ilyenkor a `report.txt` hiányozhat vagy a korábbi `running` állapotot tartalmazhat.

Hibajelentésben add meg a futásazonosítót, a reprodukció lépéseit, és csatold az átnézett jelentést, JVM-azonosítót és naplókat. Az indító metaadata nem ment parancssort vagy környezetlistát. Az alkalmazás saját kimenete és JUL-naplója viszont tartalmazhat személyes adatot, útvonalat vagy paraméterértéket: megosztás előtt ezeket ellenőrizd. Automatikus feltöltés és automatikus törlés nincs.

A célzott, Python standard library alapú teszt nem módosítja a 439-es suite kiválasztását. Saját ideiglenes könyvtárakat használ; az alábbi változóval a csomagolt JAR-t is vizsgálja (nélküle a csomagolt próbákat jelzetten kihagyja; a JVM-jelpróbákhoz a Java-változó is kell):

```bash
FREECOL_DIAGNOSTIC_JAR=target/freecol/FreeCol.jar \
FREECOL_DIAGNOSTIC_JAVA="$JAVA_HOME/bin/java" \
python3 bin/tests/test_diagnostic_launcher.py
```

A smoke teszt ellenőrzi a normál `--version` kilépést, a hibás kapcsoló miatti korai hibát, valamint a debug nélküli headless indítás szándékos 1-es kilépését valódi JUL-naplóval, `INFO` és `OFF` szinten. A grafikus környezetet kikapcsolja és saját XDG-könyvtárakat használ. A szimulált JVM-es próbák a tetszőleges kilépési kód megőrzését, a buildazonosítót, a jogosultságokat, az elkülönítést, a kimeneteket és az opcióvédelmet ellenőrzik. Külön regresszió vizsgálja a valódi csomagolt parser tapadó értékeit, a csak wrappernek és a folyamatcsoportnak küldött TERM/INT/HUP jeleket, a gyermek learatását és a jelentés státuszait, a stdin megőrzését, a jelentés megnyitási/írási/átnevezési hibáit és a `CDPATH` hatását. Valódi JVM-mel wrapper-TERM és csoport-INT próba is fut. Ez nem grafikus játékpróba és nem helyettesíti a teljes `verify` futást.

## Formátum és felülvizsgálat

Az új Java-forrás és a fejlesztési szöveg legyen UTF-8 BOM nélkül. A lefedett Maven- és Java-fájlok munkafabeli sorvége LF, a Windows Wrapperé CRLF. A Git a szabályozott szövegfájlokat LF alakban tárolja. Ne alakítsd át a régi erőforrásokat és a fordításokat pusztán a szabály bevezetése miatt; ne formázd újra az érintetlen sorokat. A `git check-attr text eol -- <fájl>` megmutatja a Git-szabályt.

Átadás előtt ellenőrizd a `git diff --check`, a `git diff --cached --check` és a `git status --short` eredményét. Az új, még nem követett fájlokat külön nézd át: a normál diff nem mutatja őket. Ember és LLM által készített módosításnál egyaránt rögzítsd a változás célját, a futtatott ellenőrzéseket és azok eredményét; az LLM által javasolt parancsot és hivatkozást futtatás vagy jóváhagyás előtt ellenőrizd. Ne fogadj el megmagyarázatlan teszteltérést, hiányzó jelentést vagy ellenőrizetlen új minőségi kivételt.

## M1.13 – azonos helyi és CI-kapuk

JDK 25, Bash, GNU coreutils és Python 3 szükséges. A fenti `JAVA_HOME`,
`PATH` és abszolút `FREECOL_M2` beállítás után a GitHub Actions pontosan
ugyanezeket a parancsokat használja; a vendorok egyetlen telepítési forrása
az ellenőrző összegeket vizsgáló Bash-script:

```bash
python3 -m unittest discover -s build-support/tests -v
python3 -m unittest discover -s quality/tests -v
bash build-support/bootstrap-vendor.sh
./mvnw -B -ntp -Dmaven.repo.local="$FREECOL_M2" clean verify
./mvnw -B -ntp -Dmaven.repo.local="$FREECOL_M2" -Pquality clean verify
./mvnw -B -ntp -Dmaven.repo.local="$FREECOL_M2" -Pcoverage clean verify
./mvnw -B -ntp -Dmaven.repo.local="$FREECOL_M2" -Prelease clean verify
(cd target/release && sha256sum -c SHA256SUMS)
(cd target/freecol && java -jar FreeCol.jar --version)
```

A profil nélküli `./mvnw clean verify` továbbra is 439 referenciatesztet futtat.
A három profil explicit és független; együtt is kérhetők. A `quality` a PMD,
CPD, SpotBugs, Checkstyle és jdeps eredményét az eredeti finding-baseline-hoz
hasonlítja, és új ID vagy hiányos riport esetén megbuktatja a buildet.
Kimenete `target/quality/gate-result.json`; nem kapcsolja be a JaCoCo-t.
A `coverage` változatlanul riportot készít, nem lefedettségi minimumkapu.
`-Pquality,coverage` mellett a minőségkapu a nem üres lefedettséget is ellenőrzi.
Minden `clean` törli az előző riportokat; megőrzésükhöz másold ki a releváns
`target/quality`, `target/site/jacoco` és `target/surefire-reports` könyvtárakat.
A CI külön futásaiban a napló megőrzi a kapudöntést, de nincs riportfeltöltés.

A `release` kizárólag helyi próba: `target/release/FreeCol.zip` és
`SHA256SUMS` készül. A ZIP `freecol/` gyökerében mindkét futtatható JAR,
a runtime `jars/`, a `data/`, `schema/` és LICENSE szerepel. A rögzített POM
időbélyeggel és rendezett bejegyzésekkel készül; nem telepítő, nincs aláírás,
feltöltés vagy publikálás. A profil `maven.deploy.skip=true` beállítást ad;
a dokumentált parancs kizárólag `verify` célig megy. Kicsomagolás után a JDK
25-ös `java -jar FreeCol.jar` és `java -jar FreeCol-metaserver.jar PORT` indítható
ugyanabból a könyvtárból (`PORT`: választott portszám); a metaserver tartós hálózati szolgáltatás, nem
`--version` próba. Grafikus játékpróba továbbra is külön feladat.

A `.github/workflows/build.yml` csak a `master` és a migrációs
`sf-auto-merge` ág push/PR eseményein fut. `contents: read`, credential nélküli
checkout és immutable action SHA-k mellett sem Ant nightly-release, sem
GitHub Release publikálás nincs. A pinek upstream ellenőrzési helyei:
[checkout v6.0.2](https://github.com/actions/checkout/releases/tag/v6.0.2),
[setup-java v5.0.0](https://github.com/actions/setup-java/releases/tag/v5.0.0).

A manuális `build-manual.yml` szándékosan változatlan legacy Ant csomagolás,
saját workflow_dispatch bemenetekkel és JDK 11/21 környezettel; nem R1 CI,
és ebben a feladatban nem futtatjuk. A külön `codeql-analysis.yml` is
változatlan legacy biztonsági workflow (master push/PR és ütemezés, v2
autobuild). Nem része az R1 minőségkapunak; explicit Maven/JDK 25 CodeQL
migrációja külön döntés, nem állítjuk róla, hogy az új CI-t ellenőrzi.

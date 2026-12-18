# M1.07 – FreeCol minőségkapu

A normál build és a 439 tesztes `AllTests` változatlan. Az izolált indító a projekt gyökér-POM-jának `quality` és `coverage` profilját használja, a POM vagy a források átírása nélkül. Python 3 standard library, JDK 25 és a [fejlesztői útmutató](../DEVELOPMENT.md) szerint előkészített Maven-tár szükséges. A tesztek helyi socketet nyitnak; socketet tiltó sandboxban a teljes futás hibával leáll.

```sh
python3 quality/run.py --maven-repo /abs/path/m2 --output /abs/path/new-quality-run
python3 quality/gate.py /abs/path/new-quality-run
python3 -m unittest discover -s quality/tests
QUALITY_REPORT=/abs/path/new-quality-run python3 -m unittest discover -s quality/tests
```

A kimeneti könyvtár nem létezhet. A wrapper Maven 3.9.16-ot használ; hálózat nélküli, előkészített környezethez `--offline --maven /abs/path/apache-maven-3.9.16/bin/mvn` adható meg. A `--reports-only` csak explicit kezdeti méréshez való: riportot készít, **nem ad sikeres kapudöntést**, és nem ír baseline-t. Rutin futásban ne használjuk.

Rögzített eszközök: Maven PMD/CPD plugin 3.28.0 (PMD 7.17.0), SpotBugs plugin 4.9.8.2 (engine 4.9.8), Checkstyle plugin 3.6.0 / engine 12.3.0; a projekt meglévő JaCoCo 0.8.13 profilja; JDK 25 `jdeps`. PMD: Java errorprone szabálykészlet. CPD: 100 token. SpotBugs: Max/Low. Checkstyle: FileTabCharacter, AvoidStarImport, EmptyStatement, EqualsHashCode. Csak produkciós források; jdeps: fordított produkciós osztályok **és minden runtime JAR**, kitöltött runtime classpath. Külön hiányzófüggőség-, belsőAPI- és osztályfüggőség-riport készül. A régi Cortado és FindBugs annotation JAR kapcsolatai is láthatók.

A `baseline.json` tételes, verziózandó leltár. Az ID eszköz + a repo-relatív útvonal, szabály, szimbólum és forráskontextus SHA-256 lenyomata + előfordulássorszám. SpotBugsnál az `instanceHash` és szimbólumok, CPD-nél a duplikált blokkok, jdepsnél az osztálykapcsolatok adják a kontextust. A puszta sorbeszúrás általában nem változtat ID-t; a környezet vagy útvonal megváltozása konzervatívan új ID-t eredményezhet. Átnevezéskor nincs automatikus elfogadás. Az új ID akkor is blokkol, ha másik régi eltűnt. Az `approvals.json` alapból `{}`; kivétel csak pontos ID → nem üres, érdemi felülvizsgálati indok formában adható.

Hiányzó, sérült, utólag változott riport, feldolgozási hiba, hiányos CPD/Checkstyle-forrásleltár, hibás/kihagyott referenciateszt vagy üres lefedettség hibát jelent. A manifest ellenőrző összegeket tartalmaz a forrásokhoz és riportokhoz. A kapu mindig újraolvassa a nyers riportokat; a findings.json önmagában nem bizonyíték. A régi gate-result.json-t ellenőrzés előtt eltávolítja, hogy hiba után ne maradjon korábbi sikeres döntés. Konfigurációváltozás külön baseline-felülvizsgálatot igényel.

Nincs automatikus baseline-frissítés. Szándékos felülvizsgálatkor először külön reports-only futás, a forráslenyomatok és feldolgozási állapot ellenőrzése, majd a nyers riportok és az ID-k kézi áttekintése szükséges. Csak ezután módosítható külön diffben a baseline `findings`, `source_hashes`, `quality_config` és `evidence` mezője. A hibák elfedésére baseline-t frissíteni tilos.

Az ArchUnit külön Maven-projekt, kizárólag explicit `architecture` profillal; nem kerül a játék teszt-classpathjára és nem változtatja az AllTests kiválasztását:

```sh
JAVA_HOME=/usr/lib/jvm/java-25-openjdk ./mvnw -B -ntp \
  -Dmaven.repo.local=/abs/path/m2 -f quality/archunit/pom.xml -Parchitecture \
  -Dfreecol.classes=/abs/path/new-quality-run/work/target/classes test
```

ArchUnit 1.4.1, JUnit 4.13.2; import- és szabályfuttatási smoke teszt. Még nem állít fel modell–UI vagy más, M3/M5-ben eldöntendő architekturális határt. Saját kimenet: `target/archunit`; profil nélkül a suite nem fordul és nem fut.

Valódi analizátoros negatív regresszió, produkciós forrás módosítása nélkül:

```sh
python3 quality/tests/analyzer_regression.py --maven /abs/path/apache-maven-3.9.16/bin/mvn \
  --maven-repo /abs/path/m2 --output /abs/path/new-negative-probe
```

A próba két valódi Checkstyle-futásban egy régi hibát új hibára cserél azonos darabszám mellett; az új ID jóváhagyás nélkül blokkol, pontos ID-jóváhagyással átmegy.

## Közvetlen Maven-futtatás (M1.13)

```bash
./mvnw -B -ntp -Dmaven.repo.local="$FREECOL_M2" -Pquality clean verify
./mvnw -B -ntp -Dmaven.repo.local="$FREECOL_M2" -Pquality,coverage clean verify
python3 quality/gate.py target/quality
```

A `quality` önállóan futtatja az analizátorokat, a jdeps-et és a 439-es tesztkaput. JaCoCo-jelentést csak a `coverage` profillal együtt vár el. A `coverage` önmagában jelentést készít, minimumszázalékot nem ellenőriz. Régi manifestben a `coverage_required` hiánya továbbra is kötelező lefedettséget jelent. Mindig `clean verify`-t használj, hogy ne olvass régi buildkimenetet. A közvetlen kapu bizonyítéka a `target/quality`, az izolált futtató a saját kimeneti könyvtárába teszi az elérhető bizonyítékot akkor is, ha a kapu elutasítja a változást.

A futtatott analizátorkonfiguráció a gyökér-POM-ban van. A `tests/fixtures/m107-plugins.xml` az eredeti konfiguráció változatlan, kizárólag összevetésre használt példánya. A megállapítások és jóváhagyások alapvonala változatlan. Ha az analizátorok konfigurációja szándékosan változik, az átállás külön alapvonal-felülvizsgálatot igényel. A `--reports-only` mérésből nem keletkezik automatikus kapudöntés; a CI nem használja ezt a módot.

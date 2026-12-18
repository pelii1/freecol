import com.tngtech.archunit.core.domain.JavaClasses;
import com.tngtech.archunit.core.importer.ClassFileImporter;
import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.Test;
import static org.junit.Assert.*;
import static com.tngtech.archunit.lang.syntax.ArchRuleDefinition.noClasses;

/** Import/rule plumbing only; architectural boundaries are decided in M3/M5. */
public class ArchitecturePreparationTest {
    @Test
    public void productionClassesAreImportableAndDoNotDependOnThisProbe() {
        String location = System.getProperty("freecol.classes");
        assertNotNull("Pass -Dfreecol.classes=/absolute/path/to/target/classes", location);
        Path classesPath = Path.of(location);
        assertTrue("Missing compiled production classes", Files.isDirectory(classesPath));
        JavaClasses classes = new ClassFileImporter().importPath(classesPath);
        assertTrue("Empty production import", classes.size() > 0);
        assertNotNull(classes.get("net.sf.freecol.FreeCol"));
        noClasses().should().dependOnClassesThat()
            .haveFullyQualifiedName(ArchitecturePreparationTest.class.getName()).check(classes);
    }
}

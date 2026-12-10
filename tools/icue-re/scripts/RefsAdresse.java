// Décompile les fonctions qui référencent les adresses données. Usage : <sortie.c> <adr1> [adr2 ...]
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import java.io.*;
import java.util.*;

public class RefsAdresse extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        Set<Function> fs = new LinkedHashSet<>();
        try (PrintWriter w = new PrintWriter(new FileWriter(a[0]))) {
            for (int i = 1; i < a.length; i++) {
                for (Reference r : currentProgram.getReferenceManager().getReferencesTo(toAddr(a[i]))) {
                    Function f = getFunctionContaining(r.getFromAddress());
                    w.println("// réf " + a[i] + " depuis " + r.getFromAddress() + " (" + r.getReferenceType() + ") dans " + (f == null ? "?" : f.getName()));
                    if (f != null && r.getReferenceType().isWrite()) fs.add(f);
                }
            }
            DecompInterface ifc = new DecompInterface();
            ifc.openProgram(currentProgram);
            for (Function f : fs) {
                w.println("// ==== " + f.getName(true) + " @ " + f.getEntryPoint());
                DecompileResults r = ifc.decompileFunction(f, 60, monitor);
                w.println(r != null && r.decompileCompleted() ? r.getDecompiledFunction().getC() : "// échec");
            }
        }
    }
}

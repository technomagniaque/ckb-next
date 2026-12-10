// Décompile les fonctions aux adresses données. Usage : <sortie.c> <adr1> [adr2 ...]
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.listing.*;
import java.io.*;

public class DecompileAt extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        try (PrintWriter w = new PrintWriter(new FileWriter(a[0]))) {
            for (int i = 1; i < a.length; i++) {
                Function f = getFunctionAt(toAddr(a[i]));
                if (f == null) f = getFunctionContaining(toAddr(a[i]));
                w.println("// ==== " + a[i] + " " + (f == null ? "?" : f.getName(true)));
                if (f == null) continue;
                DecompileResults r = ifc.decompileFunction(f, 60, monitor);
                w.println(r != null && r.decompileCompleted() ? r.getDecompiledFunction().getC() : "// échec");
            }
        }
    }
}

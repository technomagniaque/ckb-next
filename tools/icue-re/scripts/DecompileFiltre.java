// Décompile toutes les fonctions du programme vers <sortie>/<programme>.c
// Usage (analyzeHeadless) : -postScript DecompileFiltre.java /w/sortie
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.listing.*;
import java.io.*;

public class DecompileFiltre extends GhidraScript {
    @Override
    public void run() throws Exception {
        String outDir = getScriptArgs().length > 0 ? getScriptArgs()[0] : "/w/sortie";
        new File(outDir).mkdirs();
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        File out = new File(outDir, currentProgram.getName() + "." + (getScriptArgs().length > 1 ? getScriptArgs()[1] : "bragi") + ".c");
        int n = 0, ko = 0;
        try (PrintWriter w = new PrintWriter(new BufferedWriter(new FileWriter(out)))) {
            String motif = getScriptArgs().length > 1 ? getScriptArgs()[1] : "bragi";
            for (Function f : currentProgram.getFunctionManager().getFunctions(true)) {
                if (!f.getName(true).toLowerCase().contains(motif)) continue;
                if (monitor.isCancelled()) break;
                DecompileResults r = ifc.decompileFunction(f, 60, monitor);
                w.println("// ==== " + f.getName(true) + " @ " + f.getEntryPoint());
                if (r != null && r.decompileCompleted()) {
                    w.println(r.getDecompiledFunction().getC());
                    n++;
                } else {
                    w.println("// échec de décompilation");
                    ko++;
                }
            }
        }
        println("Décompilées : " + n + ", échecs : " + ko + " -> " + out);
    }
}

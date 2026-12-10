// Décompile les fonctions qui référencent des chaînes contenant les motifs donnés (+ leurs appelants directs).
// Usage : -postScript DecompileRefs.java <sortie.c> <motif1> [motif2 ...]
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.data.StringDataInstance;
import ghidra.program.model.symbol.*;
import java.io.*;
import java.util.*;

public class DecompileRefs extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        File out = new File(a[0]);
        List<String> motifs = Arrays.asList(Arrays.copyOfRange(a, 1, a.length));
        Set<Function> cibles = new LinkedHashSet<>();
        Map<Function, String> raison = new HashMap<>();
        Listing listing = currentProgram.getListing();
        ReferenceManager rm = currentProgram.getReferenceManager();
        FunctionManager fm = currentProgram.getFunctionManager();
        for (Data d : listing.getDefinedData(true)) {
            if (monitor.isCancelled()) break;
            if (!d.hasStringValue()) continue;
            String s = StringDataInstance.getStringDataInstance(d).getStringValue();
            if (s == null) continue;
            for (String m : motifs) {
                if (!s.contains(m)) continue;
                for (Reference r : rm.getReferencesTo(d.getAddress())) {
                    Function f = fm.getFunctionContaining(r.getFromAddress());
                    if (f != null && cibles.add(f)) raison.put(f, "chaîne « " + s + " »");
                }
            }
        }
        Set<Function> appelants = new LinkedHashSet<>();
        for (Function f : cibles)
            for (Function c : f.getCallingFunctions(monitor))
                if (!cibles.contains(c) && appelants.add(c)) raison.put(c, "appelant de " + f.getName(true));
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        int n = 0;
        try (PrintWriter w = new PrintWriter(new BufferedWriter(new FileWriter(out)))) {
            List<Function> tout = new ArrayList<>(cibles); tout.addAll(appelants);
            for (Function f : tout) {
                DecompileResults r = ifc.decompileFunction(f, 120, monitor);
                w.println("// ==== " + f.getName(true) + " @ " + f.getEntryPoint() + " — " + raison.get(f));
                w.println(r != null && r.decompileCompleted() ? r.getDecompiledFunction().getC() : "// échec");
                n++;
            }
        }
        println("Fonctions décompilées : " + n + " (" + cibles.size() + " directes) -> " + out);
    }
}

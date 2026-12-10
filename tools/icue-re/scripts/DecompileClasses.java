// Décompile les fonctions dont le nom complet contient un motif, et celles des vftables des classes correspondantes.
// Usage : -postScript DecompileClasses.java <sortie.c> <motif1> [motif2 ...]
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.address.*;
import java.io.*;
import java.util.*;

public class DecompileClasses extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        List<String> motifs = Arrays.asList(Arrays.copyOfRange(a, 1, a.length));
        FunctionManager fm = currentProgram.getFunctionManager();
        Map<Function, String> cibles = new LinkedHashMap<>();
        for (Symbol s : currentProgram.getSymbolTable().getAllSymbols(true)) {
            String n = s.getName(true);
            boolean ok = false;
            for (String m : motifs) if (n.contains(m)) ok = true;
            if (!ok) continue;
            if (s.getName().contains("vftable")) {
                Address p = s.getAddress();
                for (int i = 0; i < 40; i++) {
                    Address t = toAddr(getLong(p.add(8L * i)));
                    Function f = fm.getFunctionAt(t);
                    if (f == null) break;
                    if (!cibles.containsKey(f)) cibles.put(f, n + "[" + i + "]");
                }
            } else {
                Function f = fm.getFunctionAt(s.getAddress());
                if (f != null && !cibles.containsKey(f)) cibles.put(f, n);
            }
        }
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        try (PrintWriter w = new PrintWriter(new BufferedWriter(new FileWriter(a[0])))) {
            for (Map.Entry<Function, String> e : cibles.entrySet()) {
                DecompileResults r = ifc.decompileFunction(e.getKey(), 120, monitor);
                w.println("// ==== " + e.getKey().getName(true) + " @ " + e.getKey().getEntryPoint() + " — " + e.getValue());
                w.println(r != null && r.decompileCompleted() ? r.getDecompiledFunction().getC() : "// échec");
            }
        }
        println("Fonctions décompilées : " + cibles.size() + " -> " + a[0]);
    }
}

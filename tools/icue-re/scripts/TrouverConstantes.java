// Liste et décompile les fonctions d'une plage d'adresses dont une instruction écrit une valeur immédiate donnée
// dans un octet mémoire (MOV byte ptr [...], imm). Usage : <sortie.c> <debut_hex> <fin_hex> <imm1> [imm2 ...]
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.address.*;
import ghidra.program.model.scalar.Scalar;
import java.io.*;
import java.util.*;

public class TrouverConstantes extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        AddressFactory af = currentProgram.getAddressFactory();
        Address deb = af.getAddress(a[1]), fin = af.getAddress(a[2]);
        Set<Long> imms = new HashSet<>();
        for (int i = 3; i < a.length; i++) imms.add(Long.decode(a[i]));
        Map<Function, List<String>> hits = new LinkedHashMap<>();
        InstructionIterator it = currentProgram.getListing().getInstructions(new AddressSet(deb, fin), true);
        while (it.hasNext()) {
            Instruction ins = it.next();
            if (!ins.getMnemonicString().startsWith("MOV")) continue;
            if (ins.getNumOperands() != 2) continue;
            String op0 = ins.getDefaultOperandRepresentation(0);
            if (!op0.startsWith("byte ptr")) continue;
            Scalar s = ins.getScalar(1);
            if (s == null || !imms.contains(s.getUnsignedValue())) continue;
            Function f = currentProgram.getFunctionManager().getFunctionContaining(ins.getAddress());
            if (f == null) continue;
            hits.computeIfAbsent(f, k -> new ArrayList<>()).add(ins.getAddress() + " " + ins);
        }
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        try (PrintWriter w = new PrintWriter(new FileWriter(a[0]))) {
            for (Map.Entry<Function, List<String>> e : hits.entrySet()) {
                w.println("// ==== " + e.getKey().getName(true) + " @ " + e.getKey().getEntryPoint());
                for (String h : e.getValue()) w.println("//   " + h);
                DecompileResults r = ifc.decompileFunction(e.getKey(), 60, monitor);
                w.println(r != null && r.decompileCompleted() ? r.getDecompiledFunction().getC() : "// échec");
            }
        }
        println("Fonctions trouvées : " + hits.size());
    }
}

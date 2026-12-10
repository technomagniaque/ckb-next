// Liste les symboles vftable dont le nom complet contient un motif. Usage : <sortie.txt> <motif>
import ghidra.app.script.GhidraScript;
import ghidra.program.model.symbol.*;
import java.io.*;
public class ListerVtables extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        try (PrintWriter w = new PrintWriter(new FileWriter(a[0]))) {
            for (Symbol s : currentProgram.getSymbolTable().getAllSymbols(true)) {
                String n = s.getName(true);
                if (n.contains(a[1]) && (s.getName().contains("vftable") || s.getSymbolType() == SymbolType.CLASS))
                    w.println(s.getAddress() + " " + n);
            }
        }
    }
}

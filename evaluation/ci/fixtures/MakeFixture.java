import kr.dogfoot.hwplib.object.HWPFile;
import kr.dogfoot.hwplib.object.bodytext.paragraph.Paragraph;
import kr.dogfoot.hwplib.object.bodytext.Section;
import kr.dogfoot.hwplib.tool.blankfilemaker.BlankFileMaker;
import kr.dogfoot.hwplib.writer.HWPWriter;

public class MakeFixture {
  static void add(Section section,String line) throws Exception {
    Paragraph p = section.addNewParagraph();
    p.createText(); p.createCharShape(); p.getCharShape().addParaCharShape(0,0);
    p.getHeader().setParaShapeId(3); p.getHeader().setStyleId((short)0);
    p.getText().addString(line);
  }
  public static void main(String[] args) throws Exception {
    for (int i=0; i<3; i++) {
      HWPFile h = BlankFileMaker.make();
      if (i==1) h.getFileHeader().setCompressed(false);
      Section section = h.getBodyText().getSectionList().get(0);
      Paragraph p = section.getParagraph(0);
      String status = i==1 ? "RECEIVED" : "PARTIAL";
      String until = i==1 ? "1600" : "1500";
      p.getText().addString("STATUS: "+status);
      add(section,"NEXT: "+until);
      add(section,"합성메모 QZHANBINARY"+i);
      if (i==2) add(section,"NEXT: 1600");
      HWPWriter.toFile(h, "QZHANFILENAME-"+i+".hwp");
    }
  }
}

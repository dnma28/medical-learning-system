"""Bounded, inert OOXML text extraction; all results still require original inspection."""
from __future__ import annotations

import io
import json
import posixpath
import re
import xml.etree.ElementTree as ET
import zipfile

W="{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
P="{http://schemas.openxmlformats.org/presentationml/2006/main}"
A="{http://schemas.openxmlformats.org/drawingml/2006/main}"
S="{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R="{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
REL="{http://schemas.openxmlformats.org/package/2006/relationships}"
MAX_XML=20*1024*1024

def xml(z,name):
    info=z.getinfo(name)
    if info.file_size>MAX_XML:
        raise ValueError("Oversized OOXML component; select a smaller source.")
    data=z.read(info)
    # Parse only bounded UTF-8 XML, not an encoding trick hiding a DTD.
    text = data.decode("utf-8-sig")
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper() or "\x00" in text:
        raise ValueError("OOXML DTD/ENTITY/unsupported encoding not supported.")
    return ET.fromstring(text)

def related(z,part):
    base=posixpath.dirname(part)
    rel=posixpath.join(base,"_rels",posixpath.basename(part)+".rels")
    result={}
    for item in xml(z,rel).findall(REL+"Relationship"):
        if item.get("TargetMode")=="External":
            continue
        target=item.get("Target","")
        if not target or "\\" in target or "://" in target:
            continue
        path=posixpath.normpath(target.lstrip("/") if target.startswith("/") else posixpath.join(base,target))
        if path.startswith("../") or path.startswith("/"):
            continue
        result[item.get("Id")]=path
    return result

def word(z,split):
    root=xml(z,"word/document.xml")
    body=root.find(W+"body")
    if body is None:
        raise ValueError("Missing DOCX main body.")
    blocks=[]
    # Paragraph ordinal is within the document body, not a printed page.
    for i,p in enumerate(body.iter(W+"p"),1):
        # Tabs and explicit line breaks are source structure, not arbitrary whitespace.
        text="".join((t.text or "") if t.tag==W+"t" else "\t" if t.tag==W+"tab" else
                    "\n" if t.tag in (W+"br",W+"cr") else "" for t in p.iter())
        blocks.extend(split(text,{"type":"doc_section","section":"main body (XML paragraph ordinal)","paragraph":i}))
    return blocks

def slides(z,split):
    part="ppt/presentation.xml"
    ids=xml(z,part).find(P+"sldIdLst")
    if ids is None:
        raise ValueError("No slide order found.")
    rels=related(z,part)
    blocks=[]
    for ordinal,entry in enumerate(ids,1):
        path=rels.get(entry.get(R+"id"))
        if not path or not path.startswith("ppt/slides/"):
            raise ValueError("Unresolved slide in presentation order.")
        node=xml(z,path)
        # Separate paragraphs rather than inventing visual reading order.
        for i,para in enumerate(node.iter(A+"p"),1):
            text="".join((t.text or "") if t.tag==A+"t" else "\n" if t.tag==A+"br"
                         else "" for t in para.iter())
            blocks.extend(split(text,{"type":"slide","slide":ordinal,"paragraph":i}))
    return blocks

def workbook(z,split):
    part="xl/workbook.xml"
    sheets=xml(z,part).find(S+"sheets")
    if sheets is None:
        raise ValueError("No worksheet order found.")
    rels=related(z,part)
    shared=[]
    if "xl/sharedStrings.xml" in z.namelist():
        for si in xml(z,"xl/sharedStrings.xml").findall(S+"si"):
            shared.append("".join(t.text or "" for t in si.iter(S+"t")))
    blocks=[]
    for sheet in sheets:
        path=rels.get(sheet.get(R+"id"))
        name=sheet.get("name")
        if not path or not name or not path.startswith("xl/worksheets/"):
            raise ValueError("Unresolved worksheet.")
        node=xml(z,path)
        for cell in node.iter(S+"c"):
            coord=cell.get("r","")
            if not re.fullmatch("[A-Z]{1,3}[1-9][0-9]*",coord):
                raise ValueError("Missing worksheet cell address.")
            value=cell.findtext(S+"v","")
            t=cell.get("t","n")
            if t=="s":
                try:
                    index=int(value)
                    if index<0 or index>=len(shared):
                        raise IndexError("Shared string outside original list.")
                    value=shared[index]
                except (IndexError,ValueError) as e: raise ValueError("Unresolved shared string.") from e
            elif t=="inlineStr":
                value="".join(x.text or "" for x in cell.iter(S+"t"))
            formula=cell.findtext(S+"f")
            if formula is not None:
                text=json.dumps({"cell":coord,"formula_text_not_executed":formula,"cached_value":value},ensure_ascii=False)
            elif value:
                text=json.dumps({"cell":coord,"raw_value":value,"value_type":t},ensure_ascii=False)
            else:
                continue
            for b in split(text,{"type":"sheet_range","sheet":name,"range":coord}):
                b["kind"]="table"
                blocks.append(b)
    return blocks

def read_ooxml(data,ext,split):
    if ext not in (".docx",".pptx",".xlsx"):
        raise ValueError("Only non-macro OOXML formats supported.")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos=z.infolist()
        if len(infos)>10000 or sum(i.file_size for i in infos)>80*1024*1024 or any(i.flag_bits&1 for i in infos):
            raise ValueError("Oversized OOXML archive.")
        if len({i.filename for i in infos})!=len(infos):
            raise ValueError("Duplicate OOXML members.")
        return {".docx":word,".pptx":slides,".xlsx":workbook}[ext](z,split)

#include "Mermaid.h"

#include <cassert>
#include <fstream>
#include <iostream>
#include <iterator>

std::string read(const char* filename)
{
    std::ifstream in(filename);
    assert(in);
    return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}

int main()
{
    Mermaid m;
    const auto md=read("examples/PonziCoin.md");
    const auto xml=m.Convert(md);
    assert(!m.err && !xml.empty());
    XmlDoc doc(xml);
    assert(!doc.err);
    XmlNode project=doc.XPath<XmlNode>("/Project");
    assert(project.XPath<int>("count(.//Task[Summary=1])")==5);
    assert(project.XPath<int>("count(.//Task[Milestone=1])")==6);
    assert(m.Copy(project)==md);
    assert(m.Copy(xml)==md);
    assert(m.Convert("Prose before\n"+md+"Prose after\n")==xml);
    assert(m.Copy(read("examples/PonziCoin.xml"))==md);
    const auto annotated=read("examples/Progress.md");
    assert(m.Copy(read("examples/Progress.xml"))==annotated);
    XmlDoc restored(m.Convert(annotated));
    assert(!m.err && !restored.err);
    auto demo=restored.XPath<XmlNode>("/Project");
    assert(demo.XPath<int>(".//Task[UID=20]/PercentComplete")==65);
    assert(demo.XPath<std::string>(".//Task[UID=20]/Name")=="Gantt renderer");
    assert(demo.XPath<bool>(".//Task[UID=43]/PredecessorLink[2]/PredecessorUID=20"));
    assert(m.Copy(demo)==annotated);
    std::cout<<"PASS  Annotated project, original UIDs, percentages and links\n";
    const auto example=m.Copy(read("template.xml"));
    assert(!m.err && m.Copy(m.Convert(example))==example);
    assert(m.Copy("<Project/>").empty() && m.err);
    assert(m.Copy("<!DOCTYPE Project><Project/>").empty() && m.err);
    assert(m.Convert("gantt\nOne :t, 2027-02-29, 2d").empty() && m.err);
    assert(m.Convert("gantt\nOne :t, 2028-02-29, 2d").size() && !m.err);
    assert(m.Convert(md+md).empty() && m.err);
    assert(m.Convert("gantt\nOne :2027-01-01, 4d\nTwo :after missing, 2d").empty() && m.err);
    std::cout<<"PASS  XmlDoc, XmlNode, template, PonziCoin and invalid input\n";
}

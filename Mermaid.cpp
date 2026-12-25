#include "Mermaid.h"
#include "base64.h"

#include <algorithm>
#include <cctype>
#include <libxml/chvalid.h>
#include <map>
#include <set>
#include <sstream>
#include <vector>

namespace {
using std::string;
using Nodes = std::vector<XmlNode>;
using Index = std::map<string,string>;
constexpr size_t MaxBytes = 4 * 1024 * 1024;
const string fence(3, char(96));

const std::vector<std::pair<string,string>> options = {
    {"dateFormat","DateFormat"}, {"axisFormat","AxisFormat"},
    {"tickInterval","TickInterval"}, {"todayMarker","TodayMarker"},
    {"excludes","Excludes"}, {"includes","Includes"}, {"weekday","Weekday"}
};

string trim(const string& s)
{
    auto first = s.find_first_not_of(" \t\r\n");
    if (first == string::npos) return {};
    return s.substr(first, s.find_last_not_of(" \t\r\n") - first + 1);
}

bool digits(const string& s)
{
    return !s.empty() && s.find_first_not_of("0123456789") == string::npos;
}

bool percent(const string& s)
{
    return digits(s) && (s.size()==1 || (s.size()==2 && s[0]!='0') || s=="100");
}

bool day(const string& s)
{
    if (s.size()!=10 || s[4]!='-' || s[7]!='-' || !digits(s.substr(0,4)) ||
        !digits(s.substr(5,2)) || !digits(s.substr(8))) return false;
    int y=std::stoi(s.substr(0,4)), m=std::stoi(s.substr(5,2)), d=std::stoi(s.substr(8));
    int days[]={0,31,28,31,30,31,30,31,31,30,31,30,31};
    if (y%4==0 && (y%100!=0 || y%400==0)) ++days[2];
    return y>0 && m>=1 && m<=12 && d>=1 && d<=days[m];
}

bool duration(const string& s)
{
    auto n=s.find_first_not_of("0123456789");
    if (n==0 || n==string::npos || n>7) return false;
    static const std::set<string> units={"ms","s","m","h","d","w"};
    return units.count(s.substr(n));
}

bool identifier(const string& s)
{
    static const std::set<string> reserved={"crit","active","done","milestone","after","until"};
    return !s.empty() && !reserved.count(s) && !day(s) &&
        s.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-")==string::npos;
}

bool singleLine(const string& s)
{
    return !s.empty() && s.find_first_of("\r\n;")==string::npos &&
        s.find(fence)==string::npos && s.find("%%")==string::npos;
}

// The Gantt lexer treats e.g. "Gantt renderer" as another diagram header.
// Encode the first letter with a Mermaid decimal entity. This keeps the SVG
// label intact and avoids injecting invisible characters into the XML.
string taskLabel(const string& name)
{
    static const std::set<string> keywords={
        "gantt","title","section","click","dateformat","axisformat","tickinterval",
        "todaymarker","excludes","includes","weekday","weekend","acctitle","accdescr"
    };
    string word=name.substr(0,name.find_first_of(" \t"));
    std::transform(word.begin(),word.end(),word.begin(),[](unsigned char c){return std::tolower(c);});
    if (!keywords.count(word)) return name;
    return "#"+std::to_string(int(name.front()))+";"+name.substr(1);
}

string xmlLabel(const string& label)
{
    if (label.empty() || label.front()!='#') return label;
    const size_t end=label.find(';');
    if (end<2 || end>4 || !digits(label.substr(1,end-1))) return label;
    int code=std::stoi(label.substr(1,end-1));
    if (code<65 || code>122) return label;
    string name=char(code)+label.substr(end+1);
    return taskLabel(name)==label ? name : label;
}

string field(XmlNode n, const string& child)
{
    return trim(n.XPath<string>("string(./"+child+")"));
}

XmlNode add(XmlNode parent, const string& name, const string& text={})
{
    return parent.Add<Child>(XmlElement{{},name,text});
}

// A note can contain arbitrary task text, including fences and Mermaid
// directives. Keep it on one comment line and decode only valid XML text.
bool decodeNotes(const string& encoded, string& text)
{
    constexpr auto alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    auto padding=encoded.find_first_not_of(alphabet);
    if (encoded.size()%4 || (padding!=string::npos && encoded.substr(padding)!="=" &&
                            encoded.substr(padding)!="==")) return false;
    text=base64_decode(encoded);
    if (base64_encode(text)!=encoded) return false;
    for (size_t i=0; i<text.size();) {
        int width=static_cast<int>(text.size()-i);
        int code=xmlGetUTF8Char(reinterpret_cast<const xmlChar*>(text.data()+i),&width);
        if (code<0 || !xmlIsChar(code) || (width==2 && code<0x80) ||
            (width==3 && code<0x800) || (width==4 && code<0x10000)) return false;
        i+=width;
    }
    return true;
}

// Check the small vocabulary before exporting. Only Notes accepts multiple lines.
bool shape(XmlNode node, const std::set<string>& fields, const string& repeated,
           const std::set<string>& containers, Error& err)
{
    std::set<string> seen;
    for (auto child : node.XPath<Nodes>("./*")) {
        string key=child.XPath<string>("name()");
        if (!fields.count(key) || (key!=repeated && !seen.insert(key).second)) {
            err={ERR,"Unexpected or duplicate field "+key,node.GetPath()};
            return false;
        }
        if (key=="Notes") {
            if (child.XPath<bool>("boolean(node()[not(self::text())])")) {
                err={ERR,"Notes must contain plain text only",child.GetPath()};
                return false;
            }
        } else if (!containers.count(key) && (child.XPath<bool>("boolean(./*)") ||
            !singleLine(trim(child.XPath<string>("string(.)"))))) {
            err={ERR,"Expected one nonempty line of text",child.GetPath()};
            return false;
        }
    }
    if (node.XPath<bool>("boolean(./text()[normalize-space()])")) {
        err={ERR,"Expected child elements",node.GetPath()};
        return false;
    }
    return true;
}

/** @brief Resolve numeric Project UIDs to the Mermaid IDs of preceding tasks. */
struct Writer {
    Error& err;
    std::ostringstream out;
    Index refs;
    std::set<string> ids, uids;

    explicit Writer(Error& e) : err(e) {}

    // Emit only metadata that cannot be reconstructed from the visible row.
    void comment(XmlNode task, const string& uid, const Index& metadata)
    {
        out<<"    %% <Task UID=\""<<uid<<"\"";
        for (const auto& [name,value]: metadata) out<<" "<<name<<"=\""<<value<<"\"";
        if (task.XPath<bool>("boolean(Notes)"))
            out<<" Notes64=\""<<base64_encode(task.XPath<string>("string(Notes)"))<<"\"";
        out<<"/>\n";
    }
    bool fail(XmlNode n, const string& message) {
        err={ERR,message,n.GetPath()};
        return false;
    }

    bool tasks(XmlNode list, bool grouped)
    {
        if (!list.node) { err={ERR,"Missing Tasks",{}}; return false; }
        if (!shape(list,{"Task"},"Task",{"Task"},err)) return false;
        Nodes rows=list.XPath<Nodes>("./Task");
        if (rows.empty()) return fail(list,"Add at least one Task");
        bool inSection=false;
        for (auto t: rows) {
            string uid=field(t,"UID"), name=field(t,"Name");
            if (uids.size()>=5000) return fail(t,"Maximum 5000 rows including summaries");
            if (!digits(uid) || uid.front()=='0' || !uids.insert(uid).second)
                return fail(t,"Each task needs a unique positive UID");
            if (!singleLine(name)) return fail(t,"Missing or invalid task Name");
            if (field(t,"Summary")=="1") {
                if (grouped) return fail(t,"A Gantt section cannot contain another section");
                if (!shape(t,{"UID","Name","Notes","Summary","Tasks"},"",{"Tasks"},err)) return false;
                inSection=true;
                comment(t,uid,{{"Summary","1"}});
                out<<"    section "<<name<<"\n";
                if (!tasks(t.XPath<XmlNode>("./Tasks"),true)) return false;
                continue;
            }
            if (inSection) return fail(t,"Move this task inside a summary or before the first section");
            if (!shape(t,{"UID","Name","Notes","MermaidID","Start","Duration","Finish","PredecessorLink",
                          "Milestone","Active","Critical","PercentComplete","Summary"},
                       "PredecessorLink",{"PredecessorLink"},err)) return false;
            if (name.find(':')!=string::npos)
                return fail(t,"Task name conflicts with Gantt syntax");
            string id=field(t,"MermaidID");
            if (id.empty()) id="t"+uid;
            if (!identifier(id) || !ids.insert(id).second) return fail(t,"Invalid or duplicate MermaidID "+id);

            string start=field(t,"Start"), length=field(t,"Duration"), finish=field(t,"Finish");
            auto links=t.XPath<Nodes>("./PredecessorLink");
            if (!links.empty()) {
                if (!start.empty()) return fail(t,"Choose Start or PredecessorLink");
                start="after";
                for (auto link : links) {
                    if (!shape(link,{"PredecessorUID"},"",{},err)) return false;
                    string key=field(link,"PredecessorUID");
                    if (!refs.count(key)) return fail(t,"PredecessorUID must refer to an earlier ordinary task: "+key);
                    start+=" "+refs.at(key);
                }
            } else if (!start.empty() && !day(start)) return fail(t,"Use a valid YYYY-MM-DD Start");
            if (start.empty() && refs.empty()) return fail(t,"Give the first task a Start date");
            if (length.empty()==finish.empty()) return fail(t,"Provide exactly one Duration or Finish");
            if (!length.empty() && !duration(length)) return fail(t,"Expected a duration such as 3d or 8h");
            if (!finish.empty() && (!day(finish) || (day(start) && finish<start)))
                return fail(t,"Invalid Finish date or Finish before Start");
            if (!field(t,"Summary").empty() && field(t,"Summary")!="0") return fail(t,"Summary must be 0 or 1");
            const string progress=field(t,"PercentComplete");
            const string active=field(t,"Active");
            Index metadata;
            if (!progress.empty()) {
                if (!percent(progress)) return fail(t,"PercentComplete must be an integer from 0 to 100");
                metadata["PercentComplete"]=progress;
            }
            if (field(t,"MermaidID").empty()) metadata["AutoID"]="1";
            for (const string flag: {"Critical","Active","Milestone","Summary"}) {
                string value=field(t,flag);
                if (value.empty()) continue;
                if (value!="0" && value!="1") return fail(t,flag+" must be 0 or 1");
                if (value=="0") metadata[flag]="0";
            }
            const bool done=progress=="100";
            const bool partial=!progress.empty() && progress!="0" && !done;
            if (partial && active.empty()) metadata["AutoActive"]="1";
            if (done && active=="1") metadata["Active"]="1";
            comment(t,uid,metadata);
            out<<"    "<<taskLabel(name)<<" :";
            if (field(t,"Critical")=="1") out<<"crit, ";
            if (done) out<<"done, ";
            else if (active=="1" || metadata.count("AutoActive")) out<<"active, ";
            if (field(t,"Milestone")=="1") out<<"milestone, ";
            out<<id<<", ";
            if (!start.empty()) out<<start<<", ";
            out<<(length.empty()?finish:length)<<"\n";
            refs.emplace(uid,id);
        }
        return true;
    }
};
} // namespace

std::string Mermaid::Copy(XmlNode project)
{
    err={};
    auto fail=[&](string msg) -> string { err={ERR,msg,"Project"}; return {}; };
    if (!project.node || project.XPath<string>("name()")!="Project") return fail("Select one Project");
    if (project.XPath<bool>("boolean(.//@*[name()!='JID' and name()!='JRNL' and "
                            "not(name()='STATE_JID' and parent::Project)])"))
        return fail("Project fields are elements. Unexpected XML attribute.");
    if (!shape(project,{"Name","Mermaid","Tasks"},"",{"Mermaid","Tasks"},err)) return {};
    Writer w(err);
    w.out<<fence<<"mermaid\ngantt\n";
    string title=field(project,"Name");
    if (!title.empty()) w.out<<"    title "<<title<<"\n";
    auto configs=project.XPath<Nodes>("./Mermaid");
    if (!configs.empty()) {
        std::set<string> fields;
        for (auto& opt : options) fields.insert(opt.second);
        if (!shape(configs.front(),fields,"",{},err)) return {};
    }
    if (field(project,"Mermaid/DateFormat").empty()) {
        w.out<<"    %% <Project AutoDate=\"1\"";
        if (!configs.empty()) w.out<<" Options=\"1\"";
        w.out<<"/>\n";
    }
    for (const auto& opt : options) {
        string value=field(project,"Mermaid/"+opt.second);
        if (opt.first=="dateFormat") {
            if (value.empty()) value="YYYY-MM-DD";
            if (value!="YYYY-MM-DD") return fail("This editor uses dateFormat YYYY-MM-DD");
        }
        if (!value.empty()) w.out<<"    "<<opt.first<<" "<<value<<"\n";
    }
    if (!w.tasks(project.XPath<XmlNode>("./Tasks"),false)) return {};
    string markdown=w.out.str()+fence+"\n";
    if (markdown.size()>MaxBytes) return fail("Markdown exceeds the 4 MiB import limit");
    for (size_t start=0; start<markdown.size();) {
        auto end=markdown.find('\n',start);
        if (end-start>16384) return fail("Markdown line exceeds 16 KiB");
        start=end+1;
    }
    return markdown;
}

std::string Mermaid::Copy(const string& xml)
{
    err={};
    if (xml.empty() || xml.size()>MaxBytes || xml.find('\0')!=string::npos ||
        xml.find("<!DOCTYPE")!=string::npos) {
        err={ERR,"Expected Project XML without a DTD (maximum 4 MiB)",{}};
        return {};
    }
    // Import beneath a trusted root. A serialized journal reference must never
    // cause the converter to open or save another journal.
    XmlDoc doc(std::string("<Input/>"));
    XmlNode input=doc.XPath<XmlNode>("/*");
    auto project=input.Add<Child>(xml);
    if (!project.node || input.err || project.err) {
        err={ERR,"Cannot read Project XML",input.err.msg};
        return {};
    }
    return Copy(project);
}


/** @brief Import a bare Gantt or one fenced Mermaid block. Only commit a
 * result after the same validation used by Copy succeeds.
 */
std::string Mermaid::Convert(const string& clipboard)
{
    err={};
    int lineNo=0;
    auto fail=[&](string msg) -> string {
        err={ERR,msg,lineNo ? "Clipboard line "+std::to_string(lineNo) : "Clipboard"};
        return {};
    };
    if (clipboard.size()>MaxBytes || clipboard.find('\0')!=string::npos ||
        !xmlCheckUTF8(reinterpret_cast<const xmlChar*>(clipboard.c_str())))
        return fail("Expected UTF-8 text up to 4 MiB");
    for (unsigned char c:clipboard)
        if (c<32 && c!='\t' && c!='\r' && c!='\n') return fail("Invalid XML control character");

    std::istringstream input(clipboard);
    string line;
    std::vector<string> lines;
    int begin=0, end=-1;
    bool fenced=false, inside=false;
    while (std::getline(input,line)) {
        if (lines.empty() && line.rfind("\xef\xbb\xbf",0)==0) line.erase(0,3);
        line=trim(line);
        if (line==fence+"mermaid" || line==fence+" mermaid") {
            if (fenced) return fail("Select a single Mermaid block");
            fenced=inside=true;
            begin=int(lines.size())+1;
        } else if (inside && line==fence) {
            end=int(lines.size());
            inside=false;
        }
        lines.push_back(line);
    }
    if (inside) return fail("Missing closing Markdown fence");
    if (!fenced) end=int(lines.size());

    // Reserve explicit UIDs before assigning any to plain Mermaid rows. A
    // comment belongs to the next section or task, ignoring blank lines and
    // ordinary comments. Never parse arbitrary clipboard XML as a document.
    XmlDoc annotations(std::string("<Annotations/>"));
    XmlNode root=annotations.XPath<XmlNode>("/*");
    std::set<string> reserved;
    std::map<int,Index> notes;
    Index pending, defaults;
    for (int i=begin; i<end; ++i) {
        lineNo=i+1;
        const string& row=lines[i];
        if (row.empty()) continue;
        if (row.rfind("%%",0)!=0) {
            if (!pending.empty()) {
                notes.emplace(i,std::move(pending));
                pending.clear();
            }
            continue;
        }
        const string xml=trim(row.substr(2));
        auto isTag=[&](const string& prefix) {
            return xml.rfind(prefix,0)==0 && (xml.size()==prefix.size() ||
                   string(" \t/>").find(xml[prefix.size()])!=string::npos);
        };
        const bool task=isTag("<Task");
        if (!task && !isTag("<Project")) continue;
        if (xml.size()>16384 || xml.size()<2 || xml.substr(xml.size()-2)!="/>" ||
            xml.find('<',1)!=string::npos || xml.find('>')!=xml.size()-1 ||
            xml.find_first_of("&:!")!=string::npos || xml.find(" xmlns")!=string::npos ||
            xml.find("\txmlns")!=string::npos)
            return fail("Expected a single self-closing ProjectEdit metadata element");
        XmlNode node=root.Add<Child>(xml);
        if (!node.node || root.err || node.err) return fail("Invalid XML metadata");
        Index attrs=node.Attributes();
        if (!task) {
            if (!defaults.empty() || !pending.empty() || attrs["AutoDate"]!="1" ||
                (attrs.count("Options") && attrs.at("Options")!="1") ||
                attrs.size()!=1+attrs.count("Options"))
                return fail("Invalid or duplicate Project metadata");
            defaults=attrs;
            continue;
        }
        if (!pending.empty()) return fail("Two Task comments precede one row");
        if (reserved.size()>=5000) return fail("Too many Task comments");
        const string& uid=attrs["UID"];
        if (!digits(uid) || uid.front()=='0' || !reserved.insert(uid).second)
            return fail("Expected a unique positive UID in Task metadata");
        for (const auto& [name,value]: attrs) {
            if (name=="UID" || name=="Notes64") continue;
            if (name=="PercentComplete") {
                if (!percent(value)) return fail("PercentComplete must be an integer from 0 to 100");
            } else if (name=="AutoID" || name=="AutoActive") {
                if (value!="1") return fail("Expected 1 for "+name);
            } else if (name=="Summary" || name=="Active" || name=="Critical" || name=="Milestone") {
                if (value!="0" && value!="1") return fail("Expected 0 or 1 for "+name);
            } else return fail("Unsupported Task metadata field "+name);
        }
        if (attrs.count("Notes64")) {
            if (!decodeNotes(attrs.at("Notes64"),attrs["Notes"]))
                return fail("Invalid Notes64 metadata. Expected Base64-encoded UTF-8 text.");
            attrs.erase("Notes64");
        }
        pending=std::move(attrs);
    }
    if (!pending.empty()) return fail("Task metadata has no following task");

    XmlDoc doc(std::string("<Project/>"));
    XmlNode project=doc.XPath<XmlNode>("/*");
    XmlNode config, tasks, group;
    bool header=false;
    unsigned uid=0, rows=0;
    Index known;
    std::set<string> settings;
    const Index flags={{"active","Active"},{"crit","Critical"},{"done","PercentComplete"},{"milestone","Milestone"}};
    for (int i=begin; i<end; ++i) {
        lineNo=i+1;
        string row=lines[i];
        if (row.empty() || row.rfind("%%",0)==0) {
            if (row.rfind("%%{",0)==0) return fail("Configuration directives are unsupported");
            continue;
        }
        Index& meta=notes[i];
        if (!header) {
            if (!meta.empty()) return fail("Task metadata must precede a task or section");
            if (row!="gantt") return fail("Expected a Gantt diagram beginning with gantt");
            header=true;
            continue;
        }
        auto blank=row.find_first_of(" \t");
        string key=row.substr(0,blank);
        string value=blank==string::npos ? "" : trim(row.substr(blank));
        auto opt=std::find_if(options.begin(),options.end(),[&](const auto& p){return p.first==key;});
        if (key=="title" || opt!=options.end()) {
            if (!meta.empty()) return fail("Task metadata must precede a task or section");
            if (tasks.node || value.empty() || !settings.insert(key).second)
                return fail("Provide "+key+" once before the first task");
            if (key=="title") add(project,"Name",value);
            else if (key=="dateFormat" && !defaults.empty()) {
                if (value!="YYYY-MM-DD") return fail("Conflicting generated date format");
                if (defaults.count("Options") && !config.node) config=add(project,"Mermaid");
            } else {
                if (!config.node) config=add(project,"Mermaid");
                add(config,opt->second,value);
            }
            continue;
        }
        if (++rows>5000 || row.size()>16384) return fail("Project or line too large");
        if (!tasks.node) { tasks=add(project,"Tasks"); group=tasks; }
        string num;
        if (!meta.empty()) num=meta.at("UID");
        else {
            do { num=std::to_string(++uid); } while (reserved.count(num));
        }
        if (key=="section") {
            if (!meta.empty() && (meta.size()!=2+meta.count("Notes") || meta["Summary"]!="1"))
                return fail("Section metadata needs UID and Summary=1");
            if (value.empty()) return fail("Section needs a name");
            auto section=add(tasks,"Task");
            add(section,"UID",num);
            add(section,"Name",value);
            if (meta.count("Notes")) add(section,"Notes",meta.at("Notes"));
            add(section,"Summary","1");
            group=add(section,"Tasks");
            continue;
        }
        if (meta.count("Summary") && meta.at("Summary")=="1")
            return fail("Summary metadata must precede a section");
        auto sep=row.find(':');
        if (sep==string::npos || !sep || key=="click") return fail("Expected Task name : metadata");
        string name=xmlLabel(trim(row.substr(0,sep)));
        std::vector<string> parts;
        while (sep!=string::npos) {
            auto next=row.find(',',sep+1);
            string token=trim(row.substr(sep+1,next-sep-1));
            if (token.empty()) return fail("Empty Gantt metadata field");
            parts.push_back(token);
            sep=next;
        }
        auto t=add(group,"Task");
        add(t,"UID",num);
        add(t,"Name",name);
        size_t k=0;
        Index values;
        while (k<parts.size() && flags.count(parts[k])) {
            const string& tag=parts[k++];
            if (!values.emplace(flags.at(tag),tag=="done" ? "100":"1").second)
                return fail("Duplicate Gantt tag "+tag);
        }
        if (meta.count("AutoActive")) {
            if (!values.erase("Active") || meta.count("Active") || !meta.count("PercentComplete") ||
                meta.at("PercentComplete")=="0" || meta.at("PercentComplete")=="100")
                return fail("Generated active tag conflicts with progress metadata");
        }
        for (const auto& [key,value]: meta) {
            if (key=="UID" || key=="AutoID" || key=="AutoActive") continue;
            if (values.count(key) && values.at(key)!=value)
                return fail("Gantt tag conflicts with "+key+" metadata");
            values[key]=value;
        }
        for (const auto& [name,value]: values) add(t,name,value);
        size_t count=parts.size()-k;
        if (!count || count>3) return fail("Expected optional ID, start and duration or finish");
        string id="t"+num;
        if (count==3 || (count==2 && !day(parts[k]) && parts[k].rfind("after ",0)!=0))
            id=parts[k++];
        if (!identifier(id) || known.count(id)) return fail("Invalid or duplicate task ID "+id);
        if (meta.count("AutoID")) {
            if (id!="t"+num) return fail("Generated task ID conflicts with UID");
        } else add(t,"MermaidID",id);
        if (k+1<parts.size()) {
            const auto& start=parts[k++];
            if (start.rfind("after ",0)==0) {
                std::istringstream refs(start.substr(6));
                string ref;
                while (refs>>ref) {
                    if (!known.count(ref)) return fail("Unknown or forward predecessor "+ref);
                    add(add(t,"PredecessorLink"),"PredecessorUID",known.at(ref));
                }
            } else if (day(start)) add(t,"Start",start);
            else return fail("Expected YYYY-MM-DD or after followed by earlier IDs");
        }
        if (duration(parts[k])) add(t,"Duration",parts[k]);
        else if (day(parts[k])) add(t,"Finish",parts[k]);
        else return fail("Expected a duration such as 5d or a YYYY-MM-DD finish");
        known[id]=num;
    }
    if (!defaults.empty() && !settings.count("dateFormat")) return fail("Missing generated date format");
    if (!header || known.empty()) return fail("No Gantt tasks found");
    if (Copy(project).empty()) return {};
    string xml=project.XML();
    if (project.err || xml.empty() || xml.size()>MaxBytes) return fail("Could not serialize Project within 4 MiB");
    return xml;
}

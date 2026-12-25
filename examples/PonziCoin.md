```mermaid
gantt
    title PonziCoin · Private sandbox
    dateFormat YYYY-MM-DD
    axisFormat %b %Y
    tickInterval 3month
    todayMarker off
    %% <Task UID="1" Summary="1"/>
    section Auction
    %% <Task UID="2"/>
    Two lots, three bidders :first, 2027-01-04, 14d
    %% <Task UID="3"/>
    First result :milestone, demo, after first, 0d
    %% <Task UID="4"/>
    Ties and bid revisions :rules, after first, 35d
    %% <Task UID="5"/>
    Replay after restart :replay, after rules, 35d
    %% <Task UID="6"/>
    Rules review :milestone, rulesreview, after replay, 0d
    %% <Task UID="7" Summary="1"/>
    section Enrollment
    %% <Task UID="8"/>
    Bind verified accounts :identity, after replay, 42d
    %% <Task UID="9"/>
    Enforce bid eligibility :access, after identity, 49d
    %% <Task UID="10"/>
    Eligibility review :milestone, eligibilityreview, after access, 0d
    %% <Task UID="11" Summary="1"/>
    section WordPress
    %% <Task UID="12"/>
    Launch and submit bids :entry, after access, 42d
    %% <Task UID="13"/>
    Show private results :results, after entry, 49d
    %% <Task UID="14"/>
    Site review :milestone, sitereview, after results, 0d
    %% <Task UID="15" Summary="1"/>
    section Recovery
    %% <Task UID="16"/>
    Retry a failed close :retry, after results, 49d
    %% <Task UID="17"/>
    Reconcile test awards :audit, after retry, 42d
    %% <Task UID="18"/>
    Recovery review :milestone, recoveryreview, after audit, 0d
    %% <Task UID="19" Summary="1"/>
    section Pilot
    %% <Task UID="20"/>
    Rehearse with test accounts :dryrun, after audit, 42d
    %% <Task UID="21"/>
    Invite approved testers :pilot, after dryrun, 49d
    %% <Task UID="22"/>
    Pilot review :milestone, review, after pilot, 0d
```

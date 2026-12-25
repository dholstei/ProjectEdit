```mermaid
gantt
    title ProjectEdit demonstration
    dateFormat YYYY-MM-DD
    todayMarker off
    %% <Task UID="10" Summary="1"/>
    section Development
    %% <Task UID="15" PercentComplete="100"/>
    XML editor :done, editor, 2027-01-04, 5d
    %% <Task UID="20" AutoActive="1" PercentComplete="65"/>
    #71;antt renderer :active, render, after editor, 5d
    %% <Task UID="31" PercentComplete="0"/>
    CSV support :csv, after render, 5d
    %% <Task UID="40" Summary="1"/>
    section Review
    %% <Task UID="43" PercentComplete="0"/>
    Check exported tasks :verify, after csv render, 36h
    %% <Task UID="50" PercentComplete="0"/>
    Review complete :milestone, review, after verify, 0d
```

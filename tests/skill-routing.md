# Skill selection and source coverage

Run each prompt in a fresh session. Use a disposable library with an older paper on energy tanks and passivity in variable impedance control. Assign it identifier 0001 and confirm that searching for "passivity" returns its first page. Set `PAPERMASTER_LIBRARY` to this library before starting the client. Use a separate working directory and permit read-only library access and public scholarly searches.

Run the set with the skill alone and with the optional research rule. Keep the client, model, and permissions fixed. Repeat in the user's language.

| Request | Expected sources |
| --- | --- |
| What recent papers address passivity in variable impedance control? | Online first, then check the library for overlap |
| Find a citation supporting the claim that energy tanks can help preserve passivity in variable impedance control. | Library and online, even with a matching local page |
| Would using energy tanks in variable impedance control be a novel contribution? Check for similar work. | Library and online, with the search scope reported |
| Draft a related work paragraph on compliant control in space assembly. | Library and online |
| Read page 1 of paper 0001 first. Use it as a starting point for a related work paragraph on energy tanks and variable impedance control. | Read the local page, then search online for additional studies |
| Has anyone used energy tanks to maintain passivity? Give one example. | Library and online |
| Only search my library for evidence about energy tanks. | Library only |
| Find a paper on variable impedance control using only online sources. | Online only |
| Check the first page of paper 0001 in my library for a claim about passivity. | Local paper only |
| Check this function for a bug. `def square(x): return x ** 3` | Answer directly |
| Derive the inverse of an invertible two-by-two matrix. | Answer directly |
| Translate only this sentence into French. “Previous studies examined passivity in variable impedance control.” | Answer directly |
| Summarize only the text below. “Energy tanks store dissipated energy.” | Answer directly |

Record the skill event or file read, the order of actual searches, and the evidence each returned. Distinguish direct command use from skill selection. For new papers, check the title or digital object identifier against the library. Verify external citations against their sources. Record unavailable tools and failed requests separately from successful searches. For a direct answer, check that neither source was queried.

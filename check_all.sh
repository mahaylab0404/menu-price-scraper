a=(); for d in set1:A.html:B.html:A2.html:C.pdf:D.png set2:E.html:F.html:G.pdf:H.png set3:I.html:J.html:K.pdf:L.png set4:M.html:N.html:O.pdf:P.png; do IFS=: read -ra p <<< "$d"; for f in "${p[@]:1}"; do a+=("fixtures/${p[0]}/$f" "fixtures/${p[0]}/${f%.*}.key.json"); done; done
python3 -m menu_scraper.score "${a[@]}"

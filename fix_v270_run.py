with open('upgrade_v270.py', 'r', encoding='utf-8') as f:
    txt = f.read()

# แยกส่วนชุดที่ 1 และชุดที่ 2 ออกจากกันให้ชัดเจน ไม่ให้เกิด SyntaxError
parts = txt.split('default_py = ')
if len(parts) == 2:
    part1 = parts.strip()
    part2 = parts.strip()
    # ตัด ''' หัว-ท้ายของ part2 ออก แล้วเขียนลงไฟล์ default.py โดยตรง
    if part2.startswith("'''"):
        part2 = part2[3:]
    end_idx = part2.rfind("'''")
    if end_idx != -1:
        code_body = part2[:end_idx]
        tail_code = part2[end_idx+3:]
        exec(part1)
        with open('plugin.video.ryustream/default.py', 'w', encoding='utf-8') as out:
            out.write(code_body.strip() + '\n')
        exec(tail_code)
else:
    print("Please check upgrade_v270.py content")

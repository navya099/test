(vl-load-com)

;;; ============================================================
;;; radian → DMS 문자열 변환 (반올림/자리올림 처리)
;;; ============================================================
(defun rad-to-dms (rad / deg d m s)
  (if (null rad)
    ""
    (progn
      ;; 0~2π 정규화
      (setq rad (rem (+ rad (* 2.0 pi)) (* 2.0 pi)))
      (setq deg (* rad (/ 180.0 pi)))
      (setq d (fix deg))
      (setq m (fix (* (- deg d) 60.0)))
      (setq s (* (- (* (- deg d) 60.0) m) 60.0))
      ;; 초 반올림 후 자리올림 처리
      (setq s (fix (+ s 0.5)))
      (if (>= s 60)
        (progn
          (setq s (- s 60))
          (setq m (1+ m))
          (if (>= m 60)
            (progn
              (setq m (- m 60))
              (setq d (1+ d))))))
      (strcat
        "N "
        (itoa d) "° "
        (itoa m) "' "
        (itoa s) "\""))))

;;; ============================================================
;;; 통합 리습: 측점, X, Y, EL, Tangent(vcurve) 추출
;;; ============================================================
(defun c:PROFCOORD ( / ent align profiles names i idx profile
                     sta endsta step real-sta brokenchain
                     file path count
                     v-east v-north res east-val north-val
                     elev-res elev-val
                     dist param deriv bearing-val bearing-norm
                     numberlist val disp-sta p name)

  (setq ent (car (entsel "\nSelect Civil 3D alignment: ")))
  (if (null ent) (progn (princ "\nCancelled.") (exit)))
  (if (/= (cdr (assoc 0 (entget ent))) "AECC_ALIGNMENT")
    (progn (princ "\nNot an alignment.") (exit)))

  (setq align (vlax-ename->vla-object ent))
  (setq profiles (vlax-get-property align 'Profiles))

  (setq names nil)
  (vlax-for p profiles
    (setq names (append names (list (vlax-get-property p 'Name)))))
  (if (null names) (progn (princ "\nNo profiles.") (exit)))

  (setq i 0)
  (foreach name names
    (princ (strcat "\n[" (itoa i) "] " name))
    (setq i (1+ i)))

  (setq idx (getint "\nProfile number: "))
  (if (or (null idx) (< idx 0) (>= idx (length names)))
    (progn (princ "\nInvalid.") (exit)))

  (setq profile (vlax-invoke-method profiles 'Item (nth idx names)))

  (setq brokenchain (getreal "\nBroken chain offset <0.0>: "))
  (if (null brokenchain) (setq brokenchain 0.0))

  (setq sta (+ (max (vlax-get-property align 'StartingStation)
                    (vlax-get-property profile 'StartingStation))
               brokenchain))
  (setq endsta (+ (min (vlax-get-property align 'EndingStation)
                       (vlax-get-property profile 'EndingStation))
                  brokenchain))

  (initget 6)
  (setq step (getreal "\nStation interval <5.0>: "))
  (if (null step) (setq step 5.0))

  ;; Include exact endpoints, with interior samples at the requested interval.
  (if (<= endsta sta) (progn (princ "\nInvalid station range.") (exit)))
  (setq numberlist (list sta))
  (setq val (+ sta step))
  (while (< val (- endsta 1e-6))
    (setq numberlist (cons val numberlist))
    (setq val (+ val step)))
  (setq numberlist (reverse (cons endsta numberlist)))

  (setq path (getfiled "Save profile coordinates"
                       "profile_coords.csv" "csv" 1))
  (if (null path) (progn (princ "\nCancelled.") (exit)))

  (setq file (open path "w"))
  (write-line
    "Display_Station,Real_Station,Easting,Northing,Elevation,Tangent(Rad),Tangent(DMS)"
    file)
  (setq count 0)

  (foreach disp-sta numberlist
    (setq real-sta (- disp-sta brokenchain))

    ;; 좌표 (4인자 PointLocation)
    (setq v-east  (vlax-make-variant 0.0 vlax-vbDouble))
    (setq v-north (vlax-make-variant 0.0 vlax-vbDouble))
    (setq res
      (vl-catch-all-apply
        'vlax-invoke-method
        (list align 'PointLocation
              (vlax-make-variant real-sta vlax-vbDouble)
              (vlax-make-variant 0.0 vlax-vbDouble)
              'v-east 'v-north)))

    ;; 종단 고도
    (setq elev-res
      (vl-catch-all-apply
        'vlax-invoke-method
        (list profile 'ElevationAt real-sta)))

    ;; Tangent: vlax-curve-getFirstDeriv
    (setq dist (- real-sta (vlax-get-property align 'StartingStation)))
    (setq param (vlax-curve-getParamAtDist align dist))
    (setq bearing-val
      (if param
        (progn
          (setq deriv (vlax-curve-getFirstDeriv align param))
          (- (/ pi 2.0) (atan (cadr deriv) (car deriv))))
        nil))

    ;; 0~2π 정규화 (음수 제거)
    (setq bearing-norm
      (if bearing-val
        (rem (+ bearing-val (* 2.0 pi)) (* 2.0 pi))
        nil))

    (if (not (vl-catch-all-error-p res))
      (progn
        (setq east-val (if (= (type v-east) 'VARIANT)
                           (vlax-variant-value v-east) v-east))
        (setq north-val (if (= (type v-north) 'VARIANT)
                            (vlax-variant-value v-north) v-north))
        (setq elev-val (if (vl-catch-all-error-p elev-res) nil elev-res))

        (write-line
          (strcat
            (rtos disp-sta 2 2) ","
            (rtos real-sta 2 8) ","
            (rtos east-val 2 4) ","
            (rtos north-val 2 4) ","
            (if elev-val (rtos elev-val 2 6) "") ","
            (if bearing-norm (rtos bearing-norm 2 8) "") ","
            (rad-to-dms bearing-norm))
          file)
        (setq count (1+ count)))
      (princ (strcat "\nError at " (rtos disp-sta 2 2)))))
  (close file)
  (princ (strcat "\n[완료] Exported " (itoa count) " stations."))
  (princ))